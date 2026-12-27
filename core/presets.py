"""Named formatting presets and project-level config discovery for CLI & automation."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

from .config import (
    DEFAULT_MARKDOWN_CONFIG,
    FigureSettings,
    ToolError,
    load_figure_settings,
    load_markdown_config,
    normalize_markdown_config,
    validate_figure_settings_dict,
)

_PRESET_NAME_RE = re.compile(r"^[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff._-]{0,63}$")

BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "default": {
        "description": "默认通用排版（A4 纵向、常规页边距、宋体+Times New Roman、五号 10.5pt、#→标题3）",
        "config": copy.deepcopy(DEFAULT_MARKDOWN_CONFIG),
    },
    "bid-h1": {
        "description": "标书整卷正文（A4 纵向、常规页边距、宋体+Times New Roman、小四 12pt 正文、#→标题1～####→标题4）",
        "config": normalize_markdown_config(
            {
                "page": {
                    "paper": "A4",
                    "orientation": "portrait",
                    "margin_top_cm": 2.54,
                    "margin_bottom_cm": 2.54,
                    "margin_left_cm": 3.18,
                    "margin_right_cm": 3.18,
                },
                "fonts": {
                    "chinese": "宋体",
                    "western": "Times New Roman",
                },
                "document": {
                    "heading_style_map": {
                        "1": 1,
                        "2": 2,
                        "3": 3,
                        "4": 4,
                        "5": 5,
                        "6": 6,
                    },
                    "heading_font_size": 12.0,
                    "heading_bold": True,
                    "heading_line_spacing": "1.5",
                    "body_font_size": 12.0,
                    "body_first_line_indent_chars": 2.0,
                    "body_line_spacing": "exactly",
                    "body_line_spacing_pt": 22.0,
                    "code_font_size": 10.5,
                    "code_line_spacing_pt": 20.0,
                },
                "table": {
                    "font_size": 10.5,
                    "header_bold": True,
                },
            }
        ),
    },
    "bid-subchapter": {
        "description": "标书子章节嵌入（A4 纵向、常规页边距、宋体+Times New Roman、小四 12pt 正文、#→标题3～####→标题6）",
        "config": normalize_markdown_config(
            {
                "fonts": {
                    "chinese": "宋体",
                    "western": "Times New Roman",
                },
                "document": {
                    "heading_style_map": {
                        "1": 3,
                        "2": 4,
                        "3": 5,
                        "4": 6,
                        "5": 6,
                        "6": 6,
                    },
                    "heading_font_size": 12.0,
                    "heading_bold": True,
                    "heading_line_spacing": "1.5",
                    "body_font_size": 12.0,
                    "body_first_line_indent_chars": 2.0,
                    "body_line_spacing": "exactly",
                    "body_line_spacing_pt": 22.0,
                    "code_font_size": 10.5,
                    "code_line_spacing_pt": 20.0,
                },
                "table": {
                    "font_size": 10.5,
                    "header_bold": True,
                },
            }
        ),
    },
}


# name, description, font, body size, heading size, line height, indent
for key, description, font, size, heading, height, indent in [
    ("standard", "标准中文文档", "宋体", 12, 16, 22, 2),
    ("official", "公文风格", "仿宋", 16, 18, 28, 2),
    ("report", "工作汇报", "宋体", 12, 18, 24, 2),
    ("meeting", "会议纪要", "微软雅黑", 11, 15, 20, 0),
    ("academic", "学术报告", "宋体", 12, 14, 20, 2),
    ("minimal", "极简文档", "微软雅黑", 10.5, 14, 18, 0),
]:
    BUILTIN_PRESETS[key] = {
        "description": description,
        "config": normalize_markdown_config({
            "fonts": {"chinese": font},
            "document": {
                "heading_style_map": {str(i): i for i in range(1, 7)},
                "heading_font_size": heading, "body_font_size": size,
                "body_first_line_indent_chars": indent,
                "body_line_spacing": "exactly", "body_line_spacing_pt": height,
            },
        }),
    }
BUILTIN_PRESETS["bid"] = copy.deepcopy(BUILTIN_PRESETS["bid-h1"])


def presets_dir() -> Path:
    """Return user presets directory, honoring TYPECRAFT_PRESETS_DIR / TYPECRAFT_HOME."""
    explicit = os.environ.get("TYPECRAFT_PRESETS_DIR")
    if explicit:
        return Path(explicit).expanduser().resolve()
    home_override = os.environ.get("TYPECRAFT_HOME")
    if home_override:
        return Path(home_override).expanduser().resolve() / "presets"
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "TypeCraft" / "presets"
    if sys.platform == "darwin":
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
        return base / "typecraft" / "presets"
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "typecraft" / "presets"


def _validate_preset_name(name: str) -> str:
    cleaned = str(name or "").strip()
    if not cleaned or not _PRESET_NAME_RE.fullmatch(cleaned):
        raise ToolError("方案名称只能包含中英文、数字、点、下划线和连字符，长度 1～64。")
    return cleaned


def list_presets() -> list[dict[str, Any]]:
    """Return all available presets (user presets override built-ins of the same name)."""
    items: dict[str, dict[str, Any]] = {}
    for name, entry in BUILTIN_PRESETS.items():
        items[name] = {
            "name": name,
            "source": "builtin",
            "description": entry["description"],
            "path": None,
        }
    directory = presets_dir()
    if directory.is_dir():
        for path in sorted(directory.glob("*.json")):
            name = path.stem
            description = ""
            try:
                raw = json.loads(path.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict) and isinstance(raw.get("description"), str):
                    description = raw["description"]
            except (OSError, ValueError):
                description = "（配置文件无法解析）"
            items[name] = {
                "name": name,
                "source": "user",
                "description": description or "用户自定义方案",
                "path": str(path),
            }
    return list(items.values())


def load_preset(name: str) -> tuple[dict[str, Any], str]:
    """Load and validate a named Markdown formatting preset."""
    cleaned = _validate_preset_name(name)
    user_file = presets_dir() / f"{cleaned}.json"
    if user_file.is_file():
        try:
            raw = json.loads(user_file.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ToolError(f"方案“{cleaned}”读取失败：{exc}") from exc
        if isinstance(raw, dict) and "config" in raw and isinstance(raw["config"], dict):
            config_data = raw["config"]
        elif isinstance(raw, dict):
            config_data = {k: v for k, v in raw.items() if k not in ("name", "description")}
        else:
            raise ToolError(f"方案“{cleaned}”格式无效。")
        return normalize_markdown_config(config_data), f"preset:user:{cleaned}"
    if cleaned in BUILTIN_PRESETS:
        return copy.deepcopy(BUILTIN_PRESETS[cleaned]["config"]), f"preset:builtin:{cleaned}"
    available = "、".join(item["name"] for item in list_presets())
    raise ToolError(f"未找到排版方案“{cleaned}”。可用方案：{available}")


def save_preset(
    name: str,
    config: dict[str, Any],
    *,
    description: str = "",
    overwrite: bool = False,
) -> Path:
    """Validate and save a named Markdown formatting preset to user presets directory."""
    cleaned = _validate_preset_name(name)
    normalized = normalize_markdown_config(config)
    directory = presets_dir()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{cleaned}.json"
    if target.exists() and not overwrite:
        raise ToolError(f"方案“{cleaned}”已存在，请使用 --force 覆盖。")
    payload: dict[str, Any] = {
        "name": cleaned,
        "description": str(description or "").strip() or f"自定义方案 {cleaned}",
        "config": normalized,
    }
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def delete_preset(name: str) -> Path:
    """Delete a user-defined preset."""
    cleaned = _validate_preset_name(name)
    target = presets_dir() / f"{cleaned}.json"
    if not target.is_file():
        if cleaned in BUILTIN_PRESETS:
            raise ToolError(f"“{cleaned}”是内置方案，不能删除。")
        raise ToolError(f"未找到用户方案“{cleaned}”。")
    target.unlink()
    return target


def find_project_config(start_dir: str | Path | None = None) -> Path | None:
    """Look for typecraft.json in the current directory."""
    base = Path(start_dir).expanduser().resolve() if start_dir else Path.cwd()
    candidate = base / "typecraft.json"
    if candidate.is_file():
        return candidate
    return None


def _load_project_config_dict(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ToolError(f"项目配置文件 {path} 读取失败：{exc}") from exc
    if not isinstance(data, dict):
        raise ToolError(f"项目配置文件 {path} 顶层必须为 JSON 对象。")
    return data


def resolve_markdown_config(
    *,
    config_path: str | Path | None = None,
    preset: str | None = None,
    cwd: str | Path | None = None,
) -> tuple[dict[str, Any], str]:
    """Resolve Markdown config in priority order: --config > --preset > ./typecraft.json > default."""
    if config_path and preset:
        raise ToolError("不能同时指定 --config 和 --preset，请二选一。")
    if config_path:
        return load_markdown_config(config_path), f"file:{Path(config_path).expanduser().resolve()}"
    if preset:
        return load_preset(preset)
    project_file = find_project_config(cwd)
    if project_file is not None:
        data = _load_project_config_dict(project_file)
        if isinstance(data.get("markdown"), dict):
            return normalize_markdown_config(data["markdown"]), f"project:{project_file}"
        if isinstance(data.get("preset"), str) and data["preset"].strip():
            cfg, _ = load_preset(data["preset"].strip())
            return cfg, f"project:{project_file}(preset:{data['preset'].strip()})"
        if any(k in data for k in ("page", "fonts", "document", "table")):
            return normalize_markdown_config(data), f"project:{project_file}"
    return normalize_markdown_config(), "default"


def resolve_figure_settings(
    *,
    config_path: str | Path | None = None,
    cwd: str | Path | None = None,
) -> tuple[FigureSettings, str]:
    """Resolve figure settings in priority order: --fig-config > ./typecraft.json > default."""
    if config_path:
        return load_figure_settings(config_path), f"file:{Path(config_path).expanduser().resolve()}"
    project_file = find_project_config(cwd)
    if project_file is not None:
        data = _load_project_config_dict(project_file)
        if isinstance(data.get("figures"), dict):
            return validate_figure_settings_dict(data["figures"]), f"project:{project_file}"
    return FigureSettings(), "default"
