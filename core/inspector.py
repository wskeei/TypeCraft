"""Preflight Markdown & figure-marker inspector for AI/CLI workflows."""
from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from .config import ToolError
from .figure_inserter import FILENAME, MARKER, normal, png_dimensions, title_key
from .markdown_parser import (
    clean_inline_markdown,
    is_fence,
    is_horizontal_rule,
    is_separator_row,
    looks_like_pipe_row,
    normalize_line_breaks,
    parse_markdown,
    split_markdown_row,
)
from .renderer import SUPPORTED_SOURCE_EXTENSIONS

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")


def _scan_markdown_markers(
    text: str,
    source_label: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], list[str]]:
    """Scan raw Markdown lines to find valid figure markers, block sequence, and misplaced/malformed ones."""
    lines = normalize_line_breaks(text).split("\n")
    markers: list[dict[str, Any]] = []
    sequence: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    in_fence = False
    i = 0

    while i < len(lines):
        raw_line = str(lines[i] or "")
        line = raw_line.strip()
        line_no = i + 1

        if is_fence(line):
            in_fence = not in_fence
            i += 1
            continue

        if in_fence:
            if line:
                sequence.append({"kind": "code", "source": source_label, "line": line_no})
            if "此处插入图" in normal(line):
                errors.append(
                    f"{source_label}:{line_no}：插图标记位于代码块中，请移出为独立普通段落：{line[:100]}"
                )
            i += 1
            continue

        if not line or is_horizontal_rule(line):
            i += 1
            continue

        # Markdown table
        if (
            i + 1 < len(lines)
            and looks_like_pipe_row(line)
            and is_separator_row(split_markdown_row(lines[i + 1]))
        ):
            sequence.append({"kind": "table", "source": source_label, "line": line_no})
            table_idx = i
            while table_idx < len(lines):
                tline = str(lines[table_idx] or "").strip()
                if table_idx > i + 1 and (not tline or not looks_like_pipe_row(tline)):
                    break
                if "此处插入图" in normal(tline):
                    errors.append(
                        f"{source_label}:{table_idx + 1}：插图标记位于表格中，请改为正文独立段落：{tline[:100]}"
                    )
                table_idx += 1
            i = table_idx
            continue

        # Heading
        heading_match = _HEADING_RE.match(line)
        if heading_match:
            sequence.append({"kind": "heading", "source": source_label, "line": line_no})
            if "此处插入图" in normal(line):
                errors.append(
                    f"{source_label}:{line_no}：插图标记位于标题行中，请改为正文独立段落：{line[:100]}"
                )
            i += 1
            continue

        # Body line (possibly prefixed with blockquote or list marker)
        had_prefix = bool(re.match(r"^(?:>\s?|[-*+]\s+|\[[ xX]\]\s+)", line))
        body = re.sub(r"^>\s?", "", line)
        body = re.sub(r"^[-*+]\s+", "", body)
        body = re.sub(r"^\[[ xX]\]\s+", "", body)
        cleaned = clean_inline_markdown(body)
        if "此处插入图" in normal(cleaned):
            match = MARKER.fullmatch(normal(cleaned).strip())
            if not match:
                sequence.append({"kind": "body", "source": source_label, "line": line_no})
                errors.append(
                    f"{source_label}:{line_no}：插图标记格式不符合规则（需为“【此处插入图 编号 图名】”且独占段落）：{cleaned[:120]}"
                )
            else:
                number = match[1]
                title = " ".join(match[2].split())
                if had_prefix:
                    warnings.append(
                        f"{source_label}:{line_no}：图 {number} 带有列表或引用前缀，建议改为纯正文独立段落。"
                    )
                marker_entry = {
                    "number": number,
                    "title": title,
                    "source": source_label,
                    "line": line_no,
                    "status": "parsed",
                    "image": None,
                }
                markers.append(marker_entry)
                sequence.append(
                    {
                        "kind": "figure_marker",
                        "source": source_label,
                        "line": line_no,
                        "number": number,
                        "title": title,
                    }
                )
        elif cleaned:
            sequence.append({"kind": "body", "source": source_label, "line": line_no})
        i += 1

    return markers, sequence, errors, warnings


def inspect_markdown(
    sources: list[tuple[str, str]],
    *,
    image_dir: str | Path | None = None,
    recursive_images: bool = True,
) -> dict[str, Any]:
    """Inspect Markdown sources for structural stats, figure markers, and optional PNG matching."""
    if not sources:
        raise ToolError("请提供至少一个 Markdown 文件。")

    all_markers: list[dict[str, Any]] = []
    all_sequence: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    block_count = 0
    heading_count = 0
    paragraph_count = 0
    code_count = 0
    table_count = 0

    for label, text in sources:
        blocks = parse_markdown(text)
        block_count += len(blocks)
        for block in blocks:
            kind = block["type"]
            if kind == "heading":
                heading_count += 1
            elif kind == "code":
                code_count += 1
            elif kind == "table":
                table_count += 1
            else:
                paragraph_count += 1
        file_markers, file_sequence, file_errors, file_warnings = _scan_markdown_markers(text, label)
        all_markers.extend(file_markers)
        all_sequence.extend(file_sequence)
        errors.extend(file_errors)
        warnings.extend(file_warnings)

    if block_count == 0:
        errors.append("没有识别到可排版的 Markdown 内容，请检查输入文本或文件。")

    # Reject direct adjacency between tables and figure markers (prevents Word/WPS overlap)
    for idx in range(1, len(all_sequence)):
        prev_item = all_sequence[idx - 1]
        curr_item = all_sequence[idx]
        if prev_item["kind"] == "table" and curr_item["kind"] == "figure_marker":
            errors.append(
                f"{curr_item['source']}:{curr_item['line']}：图 {curr_item['number']} 与上方表格直接相连，"
                "易导致 Word/WPS 排版遮挡；请在表格与插图标记之间补充一段过渡说明文字。"
            )
        elif prev_item["kind"] == "figure_marker" and curr_item["kind"] == "table":
            errors.append(
                f"{prev_item['source']}:{prev_item['line']}：图 {prev_item['number']} 与下方表格直接相连，"
                "易导致 Word/WPS 排版遮挡；请在插图标记与表格之间补充一段过渡说明文字。"
            )

    # Check duplicate figure numbers across documents
    seen_titles: dict[str, str] = {}
    for marker in all_markers:
        num = marker["number"]
        title = marker["title"]
        if num in seen_titles:
            if title_key(seen_titles[num]) != title_key(title):
                errors.append(
                    f"图 {num}：正文中重复出现但图名不一致（“{seen_titles[num]}” vs “{title}”）。"
                )
            else:
                warnings.append(f"编号 {num} 在正文重复出现，将在每个位置插入同一张图片。")
        else:
            seen_titles[num] = title

    png_count = 0
    matched_count = 0
    missing_figures: list[dict[str, Any]] = []
    unused_images: list[str] = []
    resolved_image_dir: str | None = None

    if image_dir is not None:
        img_path = Path(image_dir).expanduser().resolve()
        resolved_image_dir = str(img_path)
        if not img_path.is_dir():
            raise ToolError(f"图片文件夹不存在：{image_dir}")
        files = sorted(
            (img_path.rglob("*") if recursive_images else img_path.iterdir()),
            key=str,
        )
        files = [p for p in files if p.is_file() and p.suffix.lower() == ".png"]
        png_count = len(files)

        index: dict[str, list[tuple[Path, str]]] = {}
        for path in files:
            match = FILENAME.fullmatch(normal(path.stem).strip())
            if match:
                index.setdefault(match[1], []).append((path, match[2]))

        used: set[Path] = set()
        for marker in all_markers:
            num = marker["number"]
            title = marker["title"]
            candidates = index.get(num, [])
            if not candidates:
                marker["status"] = "missing"
                missing_figures.append(
                    {
                        "number": num,
                        "title": title,
                        "expected_filename": f"图{num}_{title}.png",
                        "source": marker["source"],
                        "line": marker["line"],
                    }
                )
                errors.append(f"图 {num}：没有找到图片（建议命名：图{num}_{title}.png）")
                continue
            if len(candidates) > 1:
                marker["status"] = "duplicate_image"
                rel_names = "、".join(str(p.relative_to(img_path)) for p, _ in candidates)
                errors.append(f"图 {num}：存在多个同编号图片：{rel_names}")
                continue
            image, file_title = candidates[0]
            if title_key(title) != title_key(file_title):
                marker["status"] = "title_mismatch"
                marker["image"] = str(image)
                errors.append(
                    f"图 {num}：正文名称“{title}”与文件名称“{file_title}”不一致（文件：{image.relative_to(img_path)}）。"
                )
                continue
            try:
                pixels_w, pixels_h = png_dimensions(image.read_bytes())
                marker["status"] = "matched"
                marker["image"] = str(image)
                marker["pixels"] = [pixels_w, pixels_h]
                used.add(image)
                matched_count += 1
            except (OSError, ToolError) as exc:
                marker["status"] = "invalid_png"
                marker["image"] = str(image)
                errors.append(f"图 {num}：{exc}")

        unused_images = [str(p.relative_to(img_path)) for p in files if p not in used]
        if unused_images:
            warnings.append("未使用的 PNG：" + "、".join(unused_images))

    return {
        "ok": len(errors) == 0,
        "files": [label for label, _ in sources],
        "image_directory": resolved_image_dir,
        "stats": {
            "block_count": block_count,
            "heading_count": heading_count,
            "paragraph_count": paragraph_count,
            "code_count": code_count,
            "table_count": table_count,
            "figure_marker_count": len(all_markers),
        },
        "png_count": png_count,
        "matched_count": matched_count,
        "markers": all_markers,
        "missing_figures": missing_figures,
        "unused_images": unused_images,
        "errors": errors,
        "warnings": warnings,
    }


def format_inspect_report(report: dict[str, Any]) -> str:
    stats = report["stats"]
    lines = [
        f"Markdown 预检结果：{'通过' if report['ok'] else '未通过'}",
        f"输入文件：{len(report['files'])} 个",
        (
            f"内容块 {stats['block_count']} 个（标题 {stats['heading_count']} / "
            f"正文 {stats['paragraph_count']} / 代码 {stats['code_count']} / "
            f"表格 {stats['table_count']} / 插图标记 {stats['figure_marker_count']}）"
        ),
    ]
    if report["image_directory"]:
        lines.append(f"图片文件夹：{report['image_directory']}")
        lines.append(
            f"PNG {report['png_count']} 张 / 匹配 {report['matched_count']} 处 / 缺失 {len(report['missing_figures'])} 处"
        )
    for marker in report["markers"]:
        status_mark = "✓" if marker["status"] in ("matched", "parsed") else "✗"
        detail = f" → {Path(marker['image']).name}" if marker.get("image") else ""
        lines.append(
            f"{status_mark} {marker['number']} {marker['title']}{detail}（{marker['source']}:{marker['line']}）"
        )
    for message in report["errors"]:
        lines.append("错误：" + message)
    for message in report["warnings"]:
        lines.append("提示：" + message)
    return "\n".join(lines) + "\n"


def _index_files_by_figure_number(
    directory: Path,
    extensions: set[str],
    recursive: bool,
) -> tuple[list[Path], dict[str, list[tuple[Path, str]]]]:
    if not directory.is_dir():
        return [], {}
    iterator = directory.rglob("*") if recursive else directory.iterdir()
    files = sorted(
        (p.resolve() for p in iterator if p.is_file() and p.suffix.lower() in extensions),
        key=lambda p: p.as_posix().casefold(),
    )
    index: dict[str, list[tuple[Path, str]]] = {}
    for path in files:
        match = FILENAME.fullmatch(normal(path.stem).strip())
        if match:
            index.setdefault(match[1], []).append((path, match[2]))
    return files, index


def build_figure_manifest(
    sources: list[tuple[str, str]],
    *,
    source_dir: str | Path | None = None,
    image_dir: str | Path | None = None,
    recursive: bool = True,
    only_pending: bool = False,
) -> dict[str, Any]:
    """Build a deterministic figure task manifest bridging Markdown markers, .drawio sources, and PNGs."""
    base_report = inspect_markdown(sources)
    src_root = Path(source_dir).expanduser().resolve() if source_dir else (Path.cwd() / "图片源文件").resolve()
    img_root = Path(image_dir).expanduser().resolve() if image_dir else (Path.cwd() / "图片_PNG").resolve()

    src_files, src_index = _index_files_by_figure_number(src_root, SUPPORTED_SOURCE_EXTENSIONS, recursive)
    png_files, png_index = _index_files_by_figure_number(img_root, {".png"}, recursive)

    errors = list(base_report["errors"])
    warnings = list(base_report["warnings"])
    tasks: list[dict[str, Any]] = []
    seen_numbers: set[str] = set()
    used_sources: set[Path] = set()
    used_pngs: set[Path] = set()

    for marker in base_report["markers"]:
        num = marker["number"]
        title = marker["title"]
        if num in seen_numbers:
            continue
        seen_numbers.add(num)

        expected_stem = f"图{num}_{title}"
        expected_drawio = str(src_root / f"{expected_stem}.drawio")
        expected_png = str(img_root / f"{expected_stem}.png")

        src_candidates = src_index.get(num, [])
        png_candidates = png_index.get(num, [])

        matched_src: Path | None = None
        matched_png: Path | None = None
        png_pixels: list[int] | None = None
        status = "missing_source"
        issue: str | None = None

        if len(src_candidates) > 1:
            status = "duplicate_source"
            issue = "存在多个同编号图表源文件：" + "、".join(p.name for p, _ in src_candidates)
            errors.append(f"图 {num}：{issue}")
        elif len(src_candidates) == 1:
            cand_path, cand_title = src_candidates[0]
            if title_key(cand_title) != title_key(title):
                status = "source_title_mismatch"
                issue = f"源文件名称“{cand_title}”与正文图名“{title}”不一致（{cand_path.name}）"
                errors.append(f"图 {num}：{issue}")
            else:
                matched_src = cand_path
                used_sources.add(cand_path)

        if len(png_candidates) > 1:
            status = "duplicate_png"
            issue = "存在多个同编号 PNG：" + "、".join(p.name for p, _ in png_candidates)
            errors.append(f"图 {num}：{issue}")
        elif len(png_candidates) == 1:
            cand_path, cand_title = png_candidates[0]
            if title_key(cand_title) != title_key(title):
                status = "png_title_mismatch"
                issue = f"PNG 名称“{cand_title}”与正文图名“{title}”不一致（{cand_path.name}）"
                errors.append(f"图 {num}：{issue}")
            else:
                try:
                    w, h = png_dimensions(cand_path.read_bytes())
                    matched_png = cand_path
                    png_pixels = [w, h]
                    used_pngs.add(cand_path)
                except (OSError, ToolError) as exc:
                    status = "invalid_png"
                    issue = str(exc)
                    errors.append(f"图 {num}：{issue}")

        if issue is None:
            if matched_png is not None:
                if matched_src is not None and matched_png.stat().st_mtime < matched_src.stat().st_mtime:
                    status = "needs_render"
                else:
                    status = "ready"
            elif matched_src is not None:
                status = "needs_render"
            else:
                status = "missing_source"

        tasks.append(
            {
                "number": num,
                "title": title,
                "marker_text": f"【此处插入图 {num} {title}】",
                "md_source": marker["source"],
                "line": marker["line"],
                "expected_stem": expected_stem,
                "expected_drawio": expected_drawio,
                "expected_png": expected_png,
                "source_file": str(matched_src) if matched_src else None,
                "png_file": str(matched_png) if matched_png else None,
                "png_pixels": png_pixels,
                "status": status,
                "issue": issue,
            }
        )

    unused_sources = [str(p.relative_to(src_root)) for p in src_files if p not in used_sources]
    unused_pngs = [str(p.relative_to(img_root)) for p in png_files if p not in used_pngs]
    if unused_sources:
        warnings.append("未被引用的图表源文件：" + "、".join(unused_sources))
    if unused_pngs:
        warnings.append("未被引用的 PNG：" + "、".join(unused_pngs))

    summary = {
        "total": len(tasks),
        "ready": sum(1 for t in tasks if t["status"] == "ready"),
        "needs_render": sum(1 for t in tasks if t["status"] == "needs_render"),
        "missing_source": sum(1 for t in tasks if t["status"] == "missing_source"),
        "error_count": sum(
            1
            for t in tasks
            if t["status"] not in ("ready", "needs_render", "missing_source")
        )
        + len(base_report["errors"]),
    }

    filtered_tasks = [t for t in tasks if t["status"] != "ready"] if only_pending else tasks
    return {
        "ok": len(errors) == 0,
        "all_ready": len(errors) == 0 and summary["ready"] == summary["total"],
        "files": base_report["files"],
        "source_directory": str(src_root),
        "image_directory": str(img_root),
        "summary": summary,
        "tasks": filtered_tasks,
        "unused_sources": unused_sources,
        "unused_pngs": unused_pngs,
        "errors": errors,
        "warnings": warnings,
    }


def format_manifest_report(manifest: dict[str, Any]) -> str:
    s = manifest["summary"]
    status_icons = {
        "ready": "✓ 已就绪",
        "needs_render": "↻ 待渲染 PNG",
        "missing_source": "○ 待绘制源文件",
    }
    lines = [
        f"配图任务清单（共 {s['total']} 张：已就绪 {s['ready']} / 待渲染 {s['needs_render']} / 待绘制 {s['missing_source']} / 异常 {s['error_count']}）",
        f"源文件目录：{manifest['source_directory']}",
        f"PNG 目录：{manifest['image_directory']}",
    ]
    for task in manifest["tasks"]:
        label = status_icons.get(task["status"], f"✗ {task['status']}")
        detail = f"（{task['issue']}）" if task.get("issue") else f" → {task['expected_stem']}.drawio"
        lines.append(f"- [{label}] 图 {task['number']} {task['title']}{detail}")
    for msg in manifest["errors"]:
        lines.append("错误：" + msg)
    for msg in manifest["warnings"]:
        lines.append("提示：" + msg)
    return "\n".join(lines) + "\n"

