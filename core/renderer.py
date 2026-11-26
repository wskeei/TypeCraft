"""Headless diagram renderer (.drawio / .mmd / .svg -> high-DPI PNG) with zero third-party deps."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

from .config import ToolError
from .figure_inserter import png_dimensions

DRAWIO_EXTENSIONS = {".drawio", ".dio", ".mmd", ".mermaid"}
SVG_EXTENSIONS = {".svg"}
SUPPORTED_SOURCE_EXTENSIONS = DRAWIO_EXTENSIONS | SVG_EXTENSIONS


def find_drawio_binary(explicit: str | Path | None = None) -> Path | None:
    """Locate local draw.io desktop CLI executable across macOS, Linux, and Windows."""
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_bin = os.environ.get("TYPECRAFT_DRAWIO_BIN")
    if env_bin:
        candidates.append(Path(env_bin).expanduser())
    for name in ("drawio", "draw.io"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    if sys.platform == "darwin":
        candidates.extend(
            [
                Path("/Applications/draw.io.app/Contents/MacOS/draw.io"),
                Path("/Applications/diagrams.net.app/Contents/MacOS/diagrams.net"),
                Path.home() / "Applications" / "draw.io.app" / "Contents" / "MacOS" / "draw.io",
            ]
        )
    elif os.name == "nt":
        for env_key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(env_key)
            if base:
                candidates.append(Path(base) / "draw.io" / "draw.io.exe")
                candidates.append(Path(base) / "Programs" / "draw.io" / "draw.io.exe")
    else:
        candidates.extend([Path("/usr/bin/drawio"), Path("/usr/local/bin/drawio"), Path("/snap/bin/drawio")])

    for path in candidates:
        try:
            if path.is_file() and os.access(path, os.X_OK):
                return path.resolve()
        except OSError:
            continue
    return None


def find_rsvg_binary() -> Path | None:
    found = shutil.which("rsvg-convert")
    return Path(found).resolve() if found else None


def _run_drawio_export(
    binary: Path,
    source: Path,
    target_png: Path,
    *,
    scale: float,
    border: int,
    transparent: bool,
    page_index: int | None,
    timeout: int,
) -> None:
    cmd = [
        str(binary),
        "-x",
        "-f",
        "png",
        "-s",
        f"{scale:g}",
        "-b",
        str(border),
        "--size",
        "diagram",
    ]
    if transparent:
        cmd.append("-t")
    if page_index is not None:
        cmd.extend(["-p", str(page_index)])
    cmd.extend(["-o", str(target_png), str(source)])

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0 or not target_png.is_file() or target_png.stat().st_size == 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        tail = "\n".join(detail.splitlines()[-8:]) if detail else f"exit code {proc.returncode}"
        raise ToolError(f"draw.io 导出失败（{source.name}）：{tail}")


def _run_rsvg_export(
    binary: Path,
    source: Path,
    target_png: Path,
    *,
    scale: float,
    timeout: int,
) -> None:
    cmd = [
        str(binary),
        "--zoom",
        f"{scale:g}",
        "-o",
        str(target_png),
        str(source),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0 or not target_png.is_file() or target_png.stat().st_size == 0:
        detail = (proc.stderr or proc.stdout or "").strip() or f"exit code {proc.returncode}"
        raise ToolError(f"rsvg-convert 导出失败（{source.name}）：{detail}")


def render_diagram(
    source: str | Path,
    output_png: str | Path,
    *,
    scale: float = 2.5,
    border: int = 12,
    transparent: bool = False,
    page_index: int | None = None,
    force: bool = False,
    drawio_bin: str | Path | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Render a single .drawio / .mmd / .svg file to a verified PNG."""
    if scale <= 0 or scale > 10:
        raise ToolError("渲染倍率 scale 必须在 0 到 10 之间（建议 2.0～3.0）。")
    if border < 0 or border > 200:
        raise ToolError("图片外边距 border 必须在 0 到 200 像素之间。")

    src_path = Path(source).expanduser().resolve()
    out_path = Path(output_png).expanduser().resolve()
    if not src_path.is_file():
        raise ToolError(f"图表源文件不存在：{source}")
    ext = src_path.suffix.lower()
    if ext not in SUPPORTED_SOURCE_EXTENSIONS:
        raise ToolError(f"不支持的图表源文件格式：{src_path.name}")
    if out_path.suffix.lower() != ".png":
        raise ToolError("渲染输出文件必须以 .png 结尾。")

    # Incremental skip if existing PNG is newer and passes integrity verification
    if not force and out_path.is_file():
        try:
            if out_path.stat().st_mtime >= src_path.stat().st_mtime:
                data = out_path.read_bytes()
                width_px, height_px = png_dimensions(data)
                return {
                    "source": str(src_path),
                    "output": str(out_path),
                    "status": "skipped_up_to_date",
                    "renderer": "cache",
                    "width_px": width_px,
                    "height_px": height_px,
                    "size_bytes": len(data),
                }
        except (OSError, ToolError):
            pass

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".typecraft_render_", suffix=".png", dir=out_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    tmp_path.unlink(missing_ok=True)

    try:
        if ext in SVG_EXTENSIONS:
            rsvg = find_rsvg_binary()
            if rsvg is not None:
                _run_rsvg_export(rsvg, src_path, tmp_path, scale=scale, timeout=timeout)
                renderer_used = "rsvg-convert"
            else:
                drawio = find_drawio_binary(drawio_bin)
                if drawio is None:
                    raise ToolError("未找到 rsvg-convert 或 draw.io 可执行程序，无法渲染 SVG。")
                _run_drawio_export(
                    drawio,
                    src_path,
                    tmp_path,
                    scale=scale,
                    border=border,
                    transparent=transparent,
                    page_index=page_index,
                    timeout=timeout,
                )
                renderer_used = "drawio"
        else:
            drawio = find_drawio_binary(drawio_bin)
            if drawio is None:
                raise ToolError(
                    "未找到本机 draw.io 桌面版可执行程序。请安装 draw.io Desktop 或通过 --drawio-bin / TYPECRAFT_DRAWIO_BIN 指定路径。"
                )
            _run_drawio_export(
                drawio,
                src_path,
                tmp_path,
                scale=scale,
                border=border,
                transparent=transparent,
                page_index=page_index,
                timeout=timeout,
            )
            renderer_used = "drawio"

        raw_png = tmp_path.read_bytes()
        width_px, height_px = png_dimensions(raw_png)
        tmp_path.replace(out_path)
        return {
            "source": str(src_path),
            "output": str(out_path),
            "status": "rendered",
            "renderer": renderer_used,
            "width_px": width_px,
            "height_px": height_px,
            "size_bytes": len(raw_png),
        }
    except subprocess.TimeoutExpired as exc:
        raise ToolError(f"渲染超时（>{timeout}s）：{src_path.name}") from exc
    finally:
        tmp_path.unlink(missing_ok=True)


def discover_diagram_sources(
    inputs: list[str | Path],
    *,
    recursive: bool = True,
) -> list[tuple[Path, Path | None]]:
    """Expand file/directory inputs into ordered (source_file, root_dir_or_None) tuples."""
    found: list[tuple[Path, Path | None]] = []
    seen: set[Path] = set()
    for raw in inputs:
        path = Path(raw).expanduser().resolve()
        if path.is_dir():
            iterator = path.rglob("*") if recursive else path.iterdir()
            files = sorted(
                (p.resolve() for p in iterator if p.is_file() and p.suffix.lower() in SUPPORTED_SOURCE_EXTENSIONS),
                key=lambda p: p.as_posix().casefold(),
            )
            for item in files:
                if item not in seen:
                    seen.add(item)
                    found.append((item, path))
        elif path.is_file():
            if path.suffix.lower() not in SUPPORTED_SOURCE_EXTENSIONS:
                raise ToolError(f"不支持的图表源文件：{path.name}（仅支持 .drawio / .dio / .mmd / .mermaid / .svg）")
            if path not in seen:
                seen.add(path)
                found.append((path, None))
        else:
            raise ToolError(f"图表源文件或目录不存在：{raw}")
    return found


def render_diagrams(
    inputs: list[str | Path],
    output_dir: str | Path,
    *,
    scale: float = 2.5,
    border: int = 12,
    transparent: bool = False,
    page_index: int | None = None,
    force: bool = False,
    recursive: bool = True,
    flatten: bool = False,
    drawio_bin: str | Path | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Batch render all discovered diagram sources to PNGs under output_dir."""
    out_root = Path(output_dir).expanduser().resolve()
    discovered = discover_diagram_sources(inputs, recursive=recursive)

    items: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    rendered_count = 0
    skipped_count = 0
    failed_count = 0

    if not discovered:
        warnings.append("未找到可渲染的图表源文件（.drawio / .dio / .mmd / .mermaid / .svg）。")

    for src_path, root_dir in discovered:
        if root_dir is not None and not flatten:
            rel_parent = src_path.parent.relative_to(root_dir)
            target_png = out_root / rel_parent / f"{src_path.stem}.png"
        else:
            target_png = out_root / f"{src_path.stem}.png"

        try:
            result = render_diagram(
                src_path,
                target_png,
                scale=scale,
                border=border,
                transparent=transparent,
                page_index=page_index,
                force=force,
                drawio_bin=drawio_bin,
                timeout=timeout,
            )
            items.append(result)
            if result["status"] == "rendered":
                rendered_count += 1
            else:
                skipped_count += 1
        except (ToolError, OSError) as exc:
            failed_count += 1
            errors.append(str(exc))
            items.append(
                {
                    "source": str(src_path),
                    "output": str(target_png),
                    "status": "failed",
                    "error": str(exc),
                }
            )

    drawio_path = find_drawio_binary(drawio_bin)
    rsvg_path = find_rsvg_binary()
    return {
        "ok": failed_count == 0,
        "output_dir": str(out_root),
        "total_count": len(discovered),
        "rendered_count": rendered_count,
        "skipped_count": skipped_count,
        "failed_count": failed_count,
        "scale": scale,
        "border": border,
        "drawio_binary": str(drawio_path) if drawio_path else None,
        "rsvg_binary": str(rsvg_path) if rsvg_path else None,
        "items": items,
        "errors": errors,
        "warnings": warnings,
    }


def format_render_report(report: dict[str, Any]) -> str:
    lines = [
        f"图表批量渲染结果：{'通过' if report['ok'] else '存在失败'}",
        f"输出目录：{report['output_dir']}",
        (
            f"共 {report['total_count']} 个源文件：新渲染 {report['rendered_count']} 张 / "
            f"跳过未变更 {report['skipped_count']} 张 / 失败 {report['failed_count']} 张"
        ),
    ]
    for item in report["items"]:
        status = item["status"]
        name = Path(item["source"]).name
        out_name = Path(item["output"]).name
        if status == "rendered":
            lines.append(f"✓ {name} → {out_name}（{item['width_px']}×{item['height_px']} px，{item['renderer']}）")
        elif status == "skipped_up_to_date":
            lines.append(f"· {name} → {out_name}（已是最新，跳过）")
        else:
            lines.append(f"✗ {name}：{item.get('error', '渲染失败')}")
    for msg in report["warnings"]:
        lines.append("提示：" + msg)
    return "\n".join(lines) + "\n"
