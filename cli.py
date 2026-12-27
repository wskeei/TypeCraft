#!/usr/bin/env python3
"""Command-line entry point for TypeCraft (Markdown->DOCX, batch figure insertion, inspection & presets)."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import fnmatch
import glob
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import (
    ToolError,
    VERSION,
    build_docx_file,
    build_figure_manifest,
    delete_preset,
    discover_diagram_sources,
    find_project_config,
    format_inspect_report,
    format_manifest_report,
    format_render_report,
    format_report,
    insert,
    inspect_markdown,
    list_presets,
    load_markdown_config,
    load_preset,
    make_plan,
    presets_dir,
    render_diagrams,
    resolve_figure_settings,
    resolve_markdown_config,
    save_preset,
)

_MD_EXTENSIONS = {".md", ".markdown", ".txt"}


def _natural_key(path: Path) -> list[tuple[int, int | str]]:
    parts = re.split(r"(\d+)", path.as_posix())
    return [(0, int(part)) if part.isdigit() else (1, part.casefold()) for part in parts]


def _emit_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _is_json_mode(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "json", False))


def _load_project_settings(cwd: Path | None = None) -> tuple[dict[str, Any], Path | None]:
    project_file = find_project_config(cwd)
    if project_file is None:
        return {}, None
    try:
        data = json.loads(project_file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ToolError(f"项目配置文件 {project_file} 读取失败：{exc}") from exc
    if not isinstance(data, dict):
        raise ToolError(f"项目配置文件 {project_file} 顶层必须为 JSON 对象。")
    return data, project_file.parent


def _matches_exclude(path: Path, base_dir: Path, patterns: list[str]) -> bool:
    if not patterns:
        return False
    try:
        rel = path.relative_to(base_dir).as_posix()
    except ValueError:
        rel = path.name
    for pattern in patterns:
        if fnmatch.fnmatch(path.name, pattern) or fnmatch.fnmatch(rel, pattern):
            return True
    return False


def _resolve_markdown_sources(
    raw_inputs: list[str] | None,
    *,
    recursive: bool = False,
    exclude: list[str] | None = None,
    project: dict[str, Any] | None = None,
    project_dir: Path | None = None,
) -> tuple[list[tuple[str, str]], list[str]]:
    """Resolve file paths, directories, globs, or '-' (stdin) into ordered (label, text) pairs."""
    project = project or {}
    base_dir = project_dir or Path.cwd()

    effective_inputs = list(raw_inputs or [])
    used_project_inputs = False
    if not effective_inputs and isinstance(project.get("inputs"), list) and project["inputs"]:
        effective_inputs = [str(item) for item in project["inputs"]]
        used_project_inputs = True
    if not effective_inputs:
        raise ToolError("请指定至少一个 Markdown 文件或目录（或在当前目录配置 typecraft.json 的 inputs）。")

    effective_recursive = recursive or (used_project_inputs and bool(project.get("recursive_inputs", False)))
    effective_exclude: list[str] = []
    if isinstance(project.get("exclude"), list):
        effective_exclude.extend(str(p) for p in project["exclude"])
    if exclude:
        effective_exclude.extend(exclude)

    resolved_sources: list[tuple[str, str]] = []
    resolved_labels: list[str] = []
    seen_paths: set[Path] = set()

    for raw in effective_inputs:
        if raw == "-":
            content = sys.stdin.read()
            resolved_sources.append(("<stdin>", content))
            resolved_labels.append("<stdin>")
            continue

        candidate = Path(raw).expanduser()
        if used_project_inputs and not candidate.is_absolute():
            candidate = base_dir / candidate

        if any(ch in raw for ch in ("*", "?", "[")):
            pattern_str = str(candidate) if (used_project_inputs and not Path(raw).is_absolute()) else raw
            matched = [Path(p).expanduser().resolve() for p in glob.glob(pattern_str, recursive=True)]
            matched = [p for p in matched if p.is_file() and p.suffix.lower() in _MD_EXTENSIONS]
            matched.sort(key=_natural_key)
            for path in matched:
                if _matches_exclude(path, base_dir, effective_exclude) or path in seen_paths:
                    continue
                seen_paths.add(path)
                resolved_sources.append((str(path), path.read_text(encoding="utf-8-sig")))
                resolved_labels.append(str(path))
            continue

        resolved = candidate.resolve()
        if resolved.is_dir():
            iterator = resolved.rglob("*") if effective_recursive else resolved.iterdir()
            files = [
                p.resolve()
                for p in iterator
                if p.is_file() and p.suffix.lower() in {".md", ".markdown"}
            ]
            files.sort(key=_natural_key)
            for path in files:
                if _matches_exclude(path, resolved, effective_exclude) or _matches_exclude(path, base_dir, effective_exclude):
                    continue
                if path in seen_paths:
                    continue
                seen_paths.add(path)
                resolved_sources.append((str(path), path.read_text(encoding="utf-8-sig")))
                resolved_labels.append(str(path))
        elif resolved.is_file():
            if resolved in seen_paths:
                continue
            seen_paths.add(resolved)
            resolved_sources.append((str(resolved), resolved.read_text(encoding="utf-8-sig")))
            resolved_labels.append(str(resolved))
        else:
            raise ToolError(f"Markdown 文件或目录不存在：{raw}")

    if not resolved_sources:
        raise ToolError("未匹配到任何 Markdown 文件，请检查输入路径或 --exclude 过滤规则。")
    return resolved_sources, resolved_labels


def _resolve_optional_path(
    cli_value: str | None,
    project: dict[str, Any],
    project_dir: Path | None,
    key: str,
) -> Path | None:
    if cli_value:
        return Path(cli_value).expanduser().resolve()
    raw = project.get(key)
    if isinstance(raw, str) and raw.strip():
        candidate = Path(raw.strip()).expanduser()
        if not candidate.is_absolute() and project_dir is not None:
            candidate = project_dir / candidate
        return candidate.resolve()
    return None


def cmd_quick(args: argparse.Namespace) -> int:
    from core.quick import convert, save_default, write_unique

    if args.set_default:
        save_default(args.set_default)
        if _is_json_mode(args):
            _emit_json({"ok": True, "preset": args.set_default})
        else:
            print(f"已设置默认方案：{args.set_default}")
        return 0
    inputs = args.input or ["-"]
    if len(inputs) > 1 and (args.output or "-" in inputs):
        raise ToolError("批量转换仅支持文件，请用 --out-dir 指定输出目录。")
    mode = "plain" if args.plain else "markdown" if args.markdown else "auto"
    results = []
    for item in inputs:
        source = None if item == "-" else Path(item).expanduser()
        if source is None and sys.stdin.isatty():
            raise ToolError("请指定输入文件或通过标准输入传入内容。")
        text = source.read_text(encoding="utf-8-sig") if source else sys.stdin.read()
        stem, data, fmt, stats = convert(text, source.name if source else "", mode,
                                         args.preset, source.parent if source else None)
        folder = Path(args.out_dir) if args.out_dir else source.parent if source else Path.cwd()
        target = Path(args.output) if args.output else folder / (stem + ".docx")
        output = write_unique(target, data, args.force and len(inputs) == 1)
        result = {"output": output}
        if args.verbose:
            result.update(format=fmt, stats=stats)
        results.append(result)
        if not _is_json_mode(args):
            print(f"已生成 DOCX：{output}")
    if _is_json_mode(args):
        payload = results[0] if len(results) == 1 else {"files": results}
        print(json.dumps({"ok": True, **payload}, ensure_ascii=False, separators=(",", ":")))
    return 0


def cmd_md(args: argparse.Namespace) -> int:
    project, project_dir = _load_project_settings()
    sources, labels = _resolve_markdown_sources(
        args.inputs,
        recursive=args.recursive,
        exclude=args.exclude,
        project=project,
        project_dir=project_dir,
    )
    config, config_source = resolve_markdown_config(config_path=args.config, preset=args.preset)
    output = _resolve_optional_path(args.output, project, project_dir, "output")
    if output is None:
        first_label = labels[0]
        if first_label == "<stdin>":
            output = (Path.cwd() / "output.docx").resolve()
        else:
            output = Path(first_label).with_suffix(".docx")

    stats = build_docx_file([text for _, text in sources], output, config, overwrite=args.force)
    if _is_json_mode(args):
        _emit_json(
            {
                "ok": True,
                "command": "md",
                "output": stats["output"],
                "inputs": labels,
                "config_source": config_source,
                "stats": stats,
            }
        )
    else:
        print(
            f"已生成 DOCX：{stats['output']}\n"
            f"输入文件：{len(labels)} 个（配置来源：{config_source}）\n"
            f"内容块 {stats['block_count']} 个（标题 {stats['heading_count']} / 正文 {stats['paragraph_count']} / "
            f"代码 {stats['code_count']} / 表格 {stats['table_count']} / 插图标记 {stats['figure_marker_count']}）"
        )
    return 0


def cmd_figures(args: argparse.Namespace) -> int:
    project, project_dir = _load_project_settings()
    settings, fig_source = resolve_figure_settings(config_path=args.config)
    plan = make_plan(args.document, args.images, settings)

    if args.check:
        report = plan.report()
        ok = len(plan.errors) == 0
        if _is_json_mode(args):
            _emit_json(
                {
                    "ok": ok,
                    "command": "figures",
                    "mode": "check",
                    "config_source": fig_source,
                    **report,
                }
            )
        else:
            print(format_report(report), end="")
        return 0 if ok else 2

    write_report = not args.no_report
    if not args.no_report and isinstance(project.get("write_report"), bool):
        write_report = project["write_report"]
    report_dir = _resolve_optional_path(args.report_dir, project, project_dir, "report_dir")

    report = insert(
        plan,
        args.output,
        overwrite=args.force,
        write_report=write_report,
        report_dir=report_dir,
    )
    if _is_json_mode(args):
        _emit_json(
            {
                "ok": True,
                "command": "figures",
                "mode": "insert",
                "config_source": fig_source,
                **report,
            }
        )
    else:
        print(format_report(report), end="")
    return 0


def _resolve_render_options(args: argparse.Namespace, project: dict[str, Any]) -> tuple[float, int, bool]:
    render_cfg = project.get("render") if isinstance(project.get("render"), dict) else {}
    scale = float(args.scale) if getattr(args, "scale", None) is not None else float(render_cfg.get("scale", 2.5))
    border = int(args.border) if getattr(args, "border", None) is not None else int(render_cfg.get("border", 12))
    transparent = bool(getattr(args, "transparent", False) or render_cfg.get("transparent", False))
    return scale, border, transparent


def cmd_pipeline(args: argparse.Namespace) -> int:
    project, project_dir = _load_project_settings()
    sources, labels = _resolve_markdown_sources(
        args.inputs,
        recursive=args.recursive,
        exclude=args.exclude,
        project=project,
        project_dir=project_dir,
    )
    md_config, md_source = resolve_markdown_config(config_path=args.md_config, preset=args.preset)
    fig_settings, fig_source = resolve_figure_settings(config_path=args.fig_config)
    images_dir = _resolve_optional_path(args.images, project, project_dir, "images")
    output = _resolve_optional_path(args.output, project, project_dir, "output")
    figure_sources_dir = _resolve_optional_path(args.sources, project, project_dir, "figure_sources")
    render_cfg = project.get("render") if isinstance(project.get("render"), dict) else {}

    if not args.check and output is None:
        first_label = labels[0]
        if first_label == "<stdin>":
            output = (Path.cwd() / "output.docx").resolve()
        else:
            output = Path(first_label).with_suffix(".docx")

    write_report = not args.no_report
    if not args.no_report and isinstance(project.get("write_report"), bool):
        write_report = project["write_report"]
    report_dir = _resolve_optional_path(args.report_dir, project, project_dir, "report_dir")

    # Optional Stage 0: Auto-render .drawio / .mmd / .svg sources to PNGs before pipeline
    should_render = False
    if args.render:
        should_render = True
    elif not args.no_render and bool(render_cfg.get("auto_render", False)) and figure_sources_dir and figure_sources_dir.is_dir():
        should_render = bool(discover_diagram_sources([figure_sources_dir], recursive=True))

    render_report: dict[str, Any] | None = None
    if should_render and not args.check:
        if figure_sources_dir is None or not figure_sources_dir.exists():
            raise ToolError("启用 --render 时需要存在图表源文件目录（通过 --sources 或 typecraft.json 的 figure_sources 指定）。")
        if images_dir is None:
            images_dir = ((project_dir or Path.cwd()) / "图片_PNG").resolve()
        scale, border, transparent = _resolve_render_options(args, project)
        render_report = render_diagrams(
            [figure_sources_dir],
            images_dir,
            scale=scale,
            border=border,
            transparent=transparent,
            force=args.force_render,
            drawio_bin=args.drawio_bin,
        )
        if not render_report["ok"]:
            if _is_json_mode(args):
                _emit_json(
                    {
                        "ok": False,
                        "command": "pipeline",
                        "mode": "build",
                        "render_report": render_report,
                        "errors": render_report["errors"],
                        "warnings": render_report["warnings"],
                    }
                )
            else:
                print(format_render_report(render_report), end="")
            return 2
        if not _is_json_mode(args):
            print(
                f"[0/2] 图表渲染完成：新渲染 {render_report['rendered_count']} 张 / 跳过 {render_report['skipped_count']} 张"
            )

    # Case 1: No images directory provided -> pure Markdown formatting / inspection
    if images_dir is None:
        if args.strict_figures:
            raise ToolError("已启用 --strict-figures，必须通过 --images 指定 PNG 图片文件夹。")
        if args.check:
            inspection = inspect_markdown(sources)
            if _is_json_mode(args):
                _emit_json(
                    {
                        "ok": inspection["ok"],
                        "command": "pipeline",
                        "mode": "check",
                        "stage2_skipped": True,
                        "stage2_skip_reason": "no_images_dir",
                        "md_config_source": md_source,
                        "inspection": inspection,
                        "errors": inspection["errors"],
                        "warnings": inspection["warnings"],
                    }
                )
            else:
                print(format_inspect_report(inspection), end="")
            return 0 if inspection["ok"] else 2

        assert output is not None
        stats = build_docx_file([text for _, text in sources], output, md_config, overwrite=args.force)
        warnings: list[str] = []
        if stats["figure_marker_count"] > 0:
            warnings.append(
                f"正文包含 {stats['figure_marker_count']} 处插图标记，但未提供 --images 目录，已仅执行 Markdown 排版。"
            )
        if _is_json_mode(args):
            _emit_json(
                {
                    "ok": True,
                    "command": "pipeline",
                    "mode": "build",
                    "output": stats["output"],
                    "inputs": labels,
                    "md_config_source": md_source,
                    "stage2_skipped": True,
                    "stage2_skip_reason": "no_images_dir",
                    "markdown_stats": stats,
                    "warnings": warnings,
                    "errors": [],
                }
            )
        else:
            print(
                f"[1/1] Markdown 排版完成：{stats['output']}\n"
                f"内容块 {stats['block_count']} 个（标题 {stats['heading_count']} / 表格 {stats['table_count']} / "
                f"插图标记 {stats['figure_marker_count']}）"
            )
            for msg in warnings:
                print(f"提示：{msg}")
        return 0

    # Case 2: Images directory provided -> Stage 1 (MD->DOCX) + Stage 2 (Figures)
    with tempfile.TemporaryDirectory(prefix="typecraft-cli-") as temp_dir:
        stem = output.stem if output is not None else "typecraft"
        stage1 = Path(temp_dir) / (stem + "_排版中间稿.docx")
        stats = build_docx_file([text for _, text in sources], stage1, md_config, overwrite=True)

        if args.keep_intermediate and not args.check:
            inter_path = Path(args.keep_intermediate).expanduser().resolve()
            if inter_path.suffix.lower() != ".docx":
                raise ToolError("--keep-intermediate 必须为 .docx 路径。")
            if inter_path.exists() and not args.force:
                raise ToolError(f"中间文件已存在：{inter_path}（请使用 --force 覆盖）。")
            inter_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(stage1, inter_path)

        # No figure markers in Markdown and not strict -> gracefully output formatted DOCX
        if stats["figure_marker_count"] == 0 and not args.strict_figures:
            warning_msg = "正文未包含插图标记，已跳过插图阶段并直接输出排版后的 Word 文档。"
            if args.check:
                if _is_json_mode(args):
                    _emit_json(
                        {
                            "ok": True,
                            "command": "pipeline",
                            "mode": "check",
                            "inputs": labels,
                            "md_config_source": md_source,
                            "fig_config_source": fig_source,
                            "stage2_skipped": True,
                            "stage2_skip_reason": "no_figure_markers",
                            "markdown_stats": stats,
                            "errors": [],
                            "warnings": [warning_msg],
                        }
                    )
                else:
                    print(
                        f"[1/2] Markdown 排版校验通过：内容块 {stats['block_count']} 个（插图标记 0 个）\n"
                        f"提示：{warning_msg}"
                    )
                return 0

            assert output is not None
            if output.suffix.lower() != ".docx":
                raise ToolError("输出文件必须以 .docx 结尾。")
            if output.exists() and not args.force:
                raise ToolError("输出文件已存在，请换一个名称或使用 --force 允许覆盖。")
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(stage1, output)
            stats["output"] = str(output)
            if _is_json_mode(args):
                _emit_json(
                    {
                        "ok": True,
                        "command": "pipeline",
                        "mode": "build",
                        "output": str(output),
                        "inputs": labels,
                        "md_config_source": md_source,
                        "fig_config_source": fig_source,
                        "stage2_skipped": True,
                        "stage2_skip_reason": "no_figure_markers",
                        "markdown_stats": stats,
                        "errors": [],
                        "warnings": [warning_msg],
                    }
                )
            else:
                print(
                    f"[1/2] Markdown 排版完成：内容块 {stats['block_count']} 个（标题 {stats['heading_count']} / "
                    f"表格 {stats['table_count']} / 插图标记 0）\n"
                    f"提示：{warning_msg}\n"
                    f"输出：{output}"
                )
            return 0

        plan = make_plan(stage1, images_dir, fig_settings)
        if args.check:
            report = plan.report()
            ok = len(plan.errors) == 0
            if _is_json_mode(args):
                _emit_json(
                    {
                        "ok": ok,
                        "command": "pipeline",
                        "mode": "check",
                        "inputs": labels,
                        "md_config_source": md_source,
                        "fig_config_source": fig_source,
                        "stage2_skipped": False,
                        "markdown_stats": stats,
                        "figure_report": report,
                        "errors": report["errors"],
                        "warnings": report["warnings"],
                    }
                )
            else:
                print(
                    f"[1/2] Markdown 排版完成：内容块 {stats['block_count']} 个"
                    f"（标题 {stats['heading_count']} / 表格 {stats['table_count']} / 插图标记 {stats['figure_marker_count']}）"
                )
                print(format_report(report), end="")
            return 0 if ok else 2

        assert output is not None
        report = insert(
            plan,
            output,
            overwrite=args.force,
            write_report=write_report,
            report_dir=report_dir,
        )
        if _is_json_mode(args):
            _emit_json(
                {
                    "ok": True,
                    "command": "pipeline",
                    "mode": "build",
                    "output": report["output"],
                    "inputs": labels,
                    "md_config_source": md_source,
                    "fig_config_source": fig_source,
                    "stage2_skipped": False,
                    "render_report": render_report,
                    "markdown_stats": stats,
                    "figure_report": report,
                    "errors": [],
                    "warnings": report["warnings"],
                }
            )
        else:
            print(
                f"[1/2] Markdown 排版完成：内容块 {stats['block_count']} 个"
                f"（标题 {stats['heading_count']} / 表格 {stats['table_count']} / 插图标记 {stats['figure_marker_count']}）"
            )
            print("[2/2] 批量插图完成：")
            print(format_report(report), end="")
        return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    project, project_dir = _load_project_settings()
    sources, _ = _resolve_markdown_sources(
        args.inputs,
        recursive=args.recursive,
        exclude=args.exclude,
        project=project,
        project_dir=project_dir,
    )
    images_dir = _resolve_optional_path(args.images, project, project_dir, "images")
    report = inspect_markdown(
        sources,
        image_dir=images_dir,
        recursive_images=not args.no_recursive_images,
    )
    if _is_json_mode(args):
        _emit_json({"command": "inspect", **report})
    else:
        print(format_inspect_report(report), end="")
    return 0 if report["ok"] else 2


def cmd_manifest(args: argparse.Namespace) -> int:
    project, project_dir = _load_project_settings()
    sources, _ = _resolve_markdown_sources(
        args.inputs,
        recursive=args.recursive,
        exclude=args.exclude,
        project=project,
        project_dir=project_dir,
    )
    src_dir = _resolve_optional_path(args.sources, project, project_dir, "figure_sources")
    img_dir = _resolve_optional_path(args.images, project, project_dir, "images")
    manifest = build_figure_manifest(
        sources,
        source_dir=src_dir,
        image_dir=img_dir,
        recursive=not args.no_recursive,
        only_pending=args.only_pending,
    )
    if args.output:
        out_path = Path(args.output).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest["manifest_file"] = str(out_path)

    if _is_json_mode(args):
        _emit_json({"command": "manifest", **manifest})
    else:
        print(format_manifest_report(manifest), end="")
        if args.output:
            print(f"清单已写入：{manifest['manifest_file']}")
    return 0 if manifest["ok"] else 2


def cmd_render(args: argparse.Namespace) -> int:
    project, project_dir = _load_project_settings()
    raw_sources = list(args.sources or [])
    if not raw_sources:
        default_src = _resolve_optional_path(None, project, project_dir, "figure_sources")
        if default_src is None:
            default_src = ((project_dir or Path.cwd()) / "图片源文件").resolve()
        raw_sources = [str(default_src)]

    output_dir = _resolve_optional_path(args.output, project, project_dir, "images")
    if output_dir is None:
        output_dir = ((project_dir or Path.cwd()) / "图片_PNG").resolve()

    scale, border, transparent = _resolve_render_options(args, project)
    report = render_diagrams(
        raw_sources,
        output_dir,
        scale=scale,
        border=border,
        transparent=transparent,
        page_index=args.page_index,
        force=args.force,
        recursive=not args.no_recursive,
        flatten=args.flatten,
        drawio_bin=args.drawio_bin,
    )
    if _is_json_mode(args):
        _emit_json({"command": "render", **report})
    else:
        print(format_render_report(report), end="")
    return 0 if report["ok"] else 2


def cmd_preset(args: argparse.Namespace) -> int:
    action = args.preset_action
    if action == "list":
        items = list_presets()
        if _is_json_mode(args):
            _emit_json(
                {
                    "ok": True,
                    "command": "preset",
                    "action": "list",
                    "presets_dir": str(presets_dir()),
                    "presets": items,
                }
            )
        else:
            print(f"用户方案目录：{presets_dir()}")
            for item in items:
                tag = "内置" if item["source"] == "builtin" else "用户"
                print(f"- {item['name']} [{tag}]：{item['description']}")
        return 0

    if action == "show":
        cfg, source = load_preset(args.name)
        if _is_json_mode(args):
            _emit_json(
                {
                    "ok": True,
                    "command": "preset",
                    "action": "show",
                    "name": args.name,
                    "source": source,
                    "config": cfg,
                }
            )
        else:
            print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return 0

    if action == "save":
        cfg = load_markdown_config(args.source_file)
        saved = save_preset(
            args.name,
            cfg,
            description=args.description or "",
            overwrite=args.force,
        )
        if _is_json_mode(args):
            _emit_json(
                {
                    "ok": True,
                    "command": "preset",
                    "action": "save",
                    "name": args.name,
                    "path": str(saved),
                }
            )
        else:
            print(f"已保存方案“{args.name}”：{saved}")
        return 0

    if action == "delete":
        deleted = delete_preset(args.name)
        if _is_json_mode(args):
            _emit_json(
                {
                    "ok": True,
                    "command": "preset",
                    "action": "delete",
                    "name": args.name,
                    "deleted": str(deleted),
                }
            )
        else:
            print(f"已删除用户方案“{args.name}”：{deleted}")
        return 0

    raise ToolError("请指定子命令：list / show / save / delete。")


def cmd_init(args: argparse.Namespace) -> int:
    target_dir = Path(args.directory).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    config_path = target_dir / "typecraft.json"
    if config_path.exists() and not args.force:
        raise ToolError(f"{config_path} 已存在，请使用 --force 覆盖。")

    # Validate preset name right away
    _, preset_source = load_preset(args.preset)

    project_payload: dict[str, Any] = {
        "preset": args.preset,
        "inputs": ["第*章*/*.md", "章节正文/*.md"] if args.scaffold else ["."],
        "recursive_inputs": not args.scaffold,
        "exclude": ["*图片绘制说明*", "00_*", "01_*", "README.md"],
        "figure_sources": args.sources,
        "images": args.images,
        "output": args.output,
        "render": {
            "scale": 2.5,
            "border": 12,
            "transparent": False,
            "auto_render": True,
        },
        "figures": asdict(resolve_figure_settings()[0]),
    }

    created_dirs: list[str] = []
    if args.scaffold:
        for rel in (args.sources, args.images, str(Path(args.output).parent)):
            if rel and rel != ".":
                folder = (target_dir / rel).resolve()
                folder.mkdir(parents=True, exist_ok=True)
                created_dirs.append(str(folder))

    config_path.write_text(json.dumps(project_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if _is_json_mode(args):
        _emit_json(
            {
                "ok": True,
                "command": "init",
                "config_path": str(config_path),
                "preset": args.preset,
                "preset_source": preset_source,
                "created_dirs": created_dirs,
            }
        )
    else:
        print(f"已创建项目配置：{config_path}（预设方案：{args.preset}）")
        for folder in created_dirs:
            print(f"已创建目录：{folder}")
    return 0


def _add_common_input_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "inputs",
        nargs="*",
        help="一个或多个 .md 文件、目录或通配符（留空时自动读取当前目录 typecraft.json 的 inputs）",
    )
    parser.add_argument("-r", "--recursive", action="store_true", help="输入为目录时递归扫描子目录中的 .md 文件")
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="排除匹配通配符的文件（可重复指定，如 --exclude '*图片绘制说明*'）",
    )


def _add_json_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="以结构化 JSON 格式输出结果（便于 AI / 脚本解析）",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="typecraft",
        description="TypeCraft 成稿工作台命令行工具（Markdown 排版、DOCX 批量插图、预检与方案管理）。",
    )
    parser.add_argument("--version", action="version", version=f"TypeCraft {VERSION}")
    parser.add_argument("--json", action="store_true", default=False, help="以结构化 JSON 格式输出结果")
    sub = parser.add_subparsers(dest="command")

    # gui
    gui_cmd = sub.add_parser("gui", help="启动本地网页工作台")
    gui_cmd.add_argument("--no-browser", action="store_true", help="仅启动服务并输出地址")
    _add_json_arg(gui_cmd)

    quick = sub.add_parser("quick", help="直接将文字或 Markdown 转成 Word，无需项目或配图")
    quick.add_argument("input", nargs="*", help="UTF-8 文件，缺省读取标准输入，自动识别格式")
    mode = quick.add_mutually_exclusive_group()
    mode.add_argument("--auto", action="store_true", help="自动识别输入格式与中文结构（默认）")
    mode.add_argument("--plain", action="store_true", help="按纯文本逐行排版")
    mode.add_argument("--markdown", action="store_true", help="强制按 Markdown 解析")
    destination = quick.add_mutually_exclusive_group()
    destination.add_argument("--out-dir", help="批量输出目录")
    quick.add_argument("--verbose", action="store_true", help="JSON 附带格式和统计")
    quick.add_argument("--set-default", help="保存默认方案并退出")
    destination.add_argument("-o", "--output", help="输出 .docx 路径")
    quick.add_argument("--preset", help="排版方案，初始为 standard")
    quick.add_argument("--force", action="store_true", help="允许覆盖已有输出文件")
    _add_json_arg(quick)

    # md
    md_cmd = sub.add_parser("md", help="将单个或多个 Markdown 文件（或目录）排版为 DOCX")
    _add_common_input_args(md_cmd)
    md_cmd.add_argument("-o", "--output", help="输出 .docx 路径")
    md_cmd.add_argument("--config", help="排版方案 JSON 文件")
    md_cmd.add_argument("--preset", help="命名排版方案（使用 typecraft preset list 查看）")
    md_cmd.add_argument("--force", action="store_true", help="允许覆盖已有输出文件")
    _add_json_arg(md_cmd)

    # figures
    fig_cmd = sub.add_parser("figures", help="为已有 DOCX 按定位符批量插入 PNG 和图名")
    fig_cmd.add_argument("document", help="已排版的 .docx 文件")
    fig_cmd.add_argument("images", help="PNG 图片文件夹")
    fig_cmd.add_argument("-o", "--output", help="输出 .docx 路径；默认自动命名且不覆盖")
    fig_cmd.add_argument("--config", help="插图配置 JSON 文件")
    fig_cmd.add_argument("--check", action="store_true", help="仅检查匹配，不写入文件")
    fig_cmd.add_argument("--force", action="store_true", help="允许覆盖已有输出文件（仍禁止覆盖原文档）")
    fig_cmd.add_argument("--no-report", action="store_true", help="不生成 .插图报告.json/.txt 附属文件")
    fig_cmd.add_argument("--report-dir", help="将插图报告写入指定目录")
    _add_json_arg(fig_cmd)

    # pipeline
    pipe_cmd = sub.add_parser("pipeline", help="一步串联：Markdown 排版为 DOCX，并按需批量插入 PNG")
    _add_common_input_args(pipe_cmd)
    pipe_cmd.add_argument("--images", help="PNG 图片文件夹（省略或正文无插图标记时自动仅输出排版稿）")
    pipe_cmd.add_argument("-o", "--output", help="最终输出 .docx 路径")
    pipe_cmd.add_argument("--md-config", help="Markdown 排版方案 JSON")
    pipe_cmd.add_argument("--preset", help="命名 Markdown 排版方案")
    pipe_cmd.add_argument("--fig-config", help="插图配置 JSON")
    pipe_cmd.add_argument("--check", action="store_true", help="仅预检排版与插图匹配，不写入最终文件")
    pipe_cmd.add_argument("--force", action="store_true", help="允许覆盖已有输出文件")
    pipe_cmd.add_argument("--no-report", action="store_true", help="不生成 .插图报告.json/.txt 附属文件")
    pipe_cmd.add_argument("--report-dir", help="将插图报告写入指定目录")
    pipe_cmd.add_argument("--strict-figures", action="store_true", help="强制要求存在插图标记和图片目录")
    pipe_cmd.add_argument("--keep-intermediate", help="额外保留第一步未插图的中间 .docx 文件路径")
    pipe_cmd.add_argument("--render", action="store_true", help="排版前先自动把 .drawio/.mmd/.svg 增量渲染为高清 PNG")
    pipe_cmd.add_argument("--no-render", action="store_true", help="禁用 typecraft.json 的 auto_render 自动渲染")
    pipe_cmd.add_argument("--force-render", action="store_true", help="与 --render 配合使用，强制重新渲染全部源文件")
    pipe_cmd.add_argument("--sources", help="图表源文件目录（默认读取 typecraft.json 的 figure_sources）")
    pipe_cmd.add_argument("--scale", type=float, default=None, help="PNG 渲染倍率（默认 2.5）")
    pipe_cmd.add_argument("--border", type=int, default=None, help="PNG 外边距像素（默认 12）")
    pipe_cmd.add_argument("--drawio-bin", help="指定 draw.io 可执行文件路径")
    _add_json_arg(pipe_cmd)

    # inspect
    inspect_cmd = sub.add_parser("inspect", help="预检 Markdown 插图定位符与 PNG 图片匹配情况")
    _add_common_input_args(inspect_cmd)
    inspect_cmd.add_argument("--images", help="可选：同时校验该 PNG 图片文件夹的编号、图名与完整性")
    inspect_cmd.add_argument("--no-recursive-images", action="store_true", help="仅扫描图片文件夹顶层，不递归子目录")
    _add_json_arg(inspect_cmd)

    # manifest
    manifest_cmd = sub.add_parser("manifest", help="提取 Markdown 待绘图片任务清单（关联 .drawio 源文件与 PNG 状态）")
    _add_common_input_args(manifest_cmd)
    manifest_cmd.add_argument("--sources", help="图表源文件目录（默认 图片源文件/ 或 typecraft.json）")
    manifest_cmd.add_argument("--images", help="PNG 图片目录（默认 图片_PNG/ 或 typecraft.json）")
    manifest_cmd.add_argument("--only-pending", action="store_true", help="仅列出尚未就绪（待绘制/待渲染/异常）的图片")
    manifest_cmd.add_argument("--no-recursive", action="store_true", help="仅扫描图片目录顶层，不递归子目录")
    manifest_cmd.add_argument("-o", "--output", help="可选：将任务清单写入 JSON 文件")
    _add_json_arg(manifest_cmd)

    # render
    render_cmd = sub.add_parser("render", help="调用本机 draw.io / rsvg-convert 批量无头导出高清 PNG")
    render_cmd.add_argument(
        "sources",
        nargs="*",
        help="一个或多个 .drawio/.mmd/.svg 文件或目录（留空时读取 typecraft.json 的 figure_sources 或 图片源文件/）",
    )
    render_cmd.add_argument("-o", "--output", help="PNG 输出目录（默认读取 typecraft.json 的 images 或 图片_PNG/）")
    render_cmd.add_argument("--scale", type=float, default=None, help="导出倍率（默认 2.5，约 250 DPI）")
    render_cmd.add_argument("--border", type=int, default=None, help="外边距像素（默认 12）")
    render_cmd.add_argument("--transparent", action="store_true", help="导出透明背景 PNG")
    render_cmd.add_argument("--page-index", type=int, default=None, help="仅导出指定页码（1-based）")
    render_cmd.add_argument("--force", action="store_true", help="强制全量重渲染（默认跳过未修改的最新 PNG）")
    render_cmd.add_argument("--no-recursive", action="store_true", help="输入为目录时不递归子目录")
    render_cmd.add_argument("--flatten", action="store_true", help="所有 PNG 扁平输出到输出目录顶层")
    render_cmd.add_argument("--drawio-bin", help="手动指定 draw.io 可执行文件路径")
    _add_json_arg(render_cmd)

    # preset
    preset_cmd = sub.add_parser("preset", help="管理 Web 与 CLI 共用的命名排版方案")
    preset_sub = preset_cmd.add_subparsers(dest="preset_action")

    p_list = preset_sub.add_parser("list", help="列出全部内置与用户方案")
    _add_json_arg(p_list)

    p_show = preset_sub.add_parser("show", help="查看指定方案的完整配置 JSON")
    p_show.add_argument("name", help="方案名称")
    _add_json_arg(p_show)

    p_save = preset_sub.add_parser("save", help="将 JSON 文件保存为命名方案")
    p_save.add_argument("name", help="方案名称")
    p_save.add_argument("--from", dest="source_file", required=True, help="源排版配置 JSON 文件路径")
    p_save.add_argument("--description", default="", help="方案说明")
    p_save.add_argument("--force", action="store_true", help="允许覆盖同名方案")
    _add_json_arg(p_save)

    p_del = preset_sub.add_parser("delete", help="删除用户方案")
    p_del.add_argument("name", help="要删除的用户方案名称")
    _add_json_arg(p_del)

    # init
    init_cmd = sub.add_parser("init", help="在项目目录初始化 typecraft.json（可选创建标书标准目录）")
    init_cmd.add_argument("directory", nargs="?", default=".", help="项目目录（默认当前目录）")
    init_cmd.add_argument("--preset", default="bid-h1", help="默认排版方案（默认 bid-h1）")
    init_cmd.add_argument("--sources", default="图片源文件", help="图表源文件目录相对路径（默认 图片源文件）")
    init_cmd.add_argument("--images", default="图片_PNG", help="PNG 图片目录相对路径（默认 图片_PNG）")
    init_cmd.add_argument("--output", default="交付输出/技术方案成品.docx", help="成品输出相对路径")
    init_cmd.add_argument("--scaffold", action="store_true", help="同时创建 图片源文件/、图片_PNG/、交付输出/ 目录")
    init_cmd.add_argument("--force", action="store_true", help="允许覆盖已有 typecraft.json")
    _add_json_arg(init_cmd)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if not args.command or args.command == "gui":
            from launcher import launch

            no_browser = bool(getattr(args, "no_browser", False))
            url = launch(not no_browser)
            if _is_json_mode(args):
                _emit_json({"ok": True, "command": "gui", "url": url})
            else:
                print(url if no_browser else "已打开 TypeCraft 成稿工作台页面。")
            return 0
        if args.command == "quick":
            return cmd_quick(args)
        if args.command == "md":
            return cmd_md(args)
        if args.command == "figures":
            return cmd_figures(args)
        if args.command == "pipeline":
            return cmd_pipeline(args)
        if args.command == "inspect":
            return cmd_inspect(args)
        if args.command == "manifest":
            return cmd_manifest(args)
        if args.command == "render":
            return cmd_render(args)
        if args.command == "preset":
            return cmd_preset(args)
        if args.command == "init":
            return cmd_init(args)
        return 0
    except (ToolError, OSError, ImportError, ValueError) as exc:
        if _is_json_mode(args):
            _emit_json(
                {
                    "ok": False,
                    "command": args.command,
                    "error": str(exc),
                    "errors": [str(exc)],
                }
            )
        else:
            print(f"处理停止：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
