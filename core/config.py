"""Configuration models, defaults, and validation for Markdown formatting and figure insertion."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
from typing import Any


class ToolError(Exception):
    """User-facing validation or processing error."""


PAPER_SIZES_CM: dict[str, tuple[float, float]] = {
    "A4": (21.0, 29.7),
    "A3": (29.7, 42.0),
    "Letter": (21.59, 27.94),
}

DEFAULT_MARKDOWN_CONFIG: dict[str, Any] = {
    "version": "1.0.0",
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
            "1": 3,
            "2": 4,
            "3": 5,
            "4": 6,
            "5": 6,
            "6": 6,
        },
        "heading_font_size": 10.5,
        "heading_bold": True,
        "heading_space_before": 0.0,
        "heading_space_after": 0.0,
        "heading_first_line_indent": 0.0,
        "heading_line_spacing": "1.5",
        "heading_line_spacing_pt": 22.0,
        "body_font_size": 10.5,
        "body_first_line_indent_chars": 2.0,
        "body_line_spacing": "exactly",
        "body_line_spacing_pt": 22.0,
        "body_space_before": 0.0,
        "body_space_after": 0.0,
        "code_font_size": 10.5,
        "code_line_spacing_pt": 22.0,
    },
    "table": {
        "font_size": 10.5,
        "header_bold": True,
        "top_padding": 0.8,
        "bottom_padding": 0.8,
        "left_padding": 2.2,
        "right_padding": 2.2,
        "minimum_column_width_cm": 1.8,
        "column_load_exponent": 0.85,
    },
}

_LEGACY_DOCUMENT_KEYS = {
    "headingStyleMap": "heading_style_map",
    "headingFontSize": "heading_font_size",
    "headingBold": "heading_bold",
    "headingSpaceBefore": "heading_space_before",
    "headingSpaceAfter": "heading_space_after",
    "headingFirstLineIndent": "heading_first_line_indent",
    "headingLineSpacing": "heading_line_spacing",
    "headingLineSpacingPt": "heading_line_spacing_pt",
    "bodyFontSize": "body_font_size",
    "bodyFirstLineIndentChars": "body_first_line_indent_chars",
    "bodyLineSpacing": "body_line_spacing",
    "bodyLineSpacingPt": "body_line_spacing_pt",
    "bodySpaceBefore": "body_space_before",
    "bodySpaceAfter": "body_space_after",
    "codeFontSize": "code_font_size",
    "codeLineSpacingPt": "code_line_spacing_pt",
}

_LEGACY_TABLE_KEYS = {
    "fontSize": "font_size",
    "headerBold": "header_bold",
    "topPadding": "top_padding",
    "bottomPadding": "bottom_padding",
    "leftPadding": "left_padding",
    "rightPadding": "right_padding",
    "minimumColumnWidthCm": "minimum_column_width_cm",
    "columnLoadExponent": "column_load_exponent",
}

_LEGACY_PAGE_KEYS = {
    "marginTopCm": "margin_top_cm",
    "marginBottomCm": "margin_bottom_cm",
    "marginLeftCm": "margin_left_cm",
    "marginRightCm": "margin_right_cm",
}


def _check_number(value: Any, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolError(f"{name} 必须为数字。")
    number = float(value)
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ToolError(f"{name} 必须在 {minimum:g} 到 {maximum:g} 之间。")
    return number


def _translate_keys(section: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    translated: dict[str, Any] = {}
    for key, value in section.items():
        translated[mapping.get(key, key)] = value
    return translated


def normalize_markdown_config(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge user overrides into defaults and validate every formatting parameter."""
    config = copy.deepcopy(DEFAULT_MARKDOWN_CONFIG)
    if overrides is None:
        return config
    if not isinstance(overrides, dict):
        raise ToolError("排版配置顶层必须为 JSON 对象。")

    # Page setup
    if "page" in overrides:
        page_in = overrides["page"]
        if not isinstance(page_in, dict):
            raise ToolError("page 配置必须为对象。")
        page_in = _translate_keys(page_in, _LEGACY_PAGE_KEYS)
        unknown = set(page_in) - set(config["page"])
        if unknown:
            raise ToolError("页面配置存在未知项：" + "、".join(sorted(unknown)))
        config["page"].update(page_in)

    page = config["page"]
    if page["paper"] not in PAPER_SIZES_CM:
        raise ToolError("纸张大小仅支持：" + "、".join(PAPER_SIZES_CM))
    if page["orientation"] not in ("portrait", "landscape"):
        raise ToolError("纸张方向仅支持 portrait（纵向）或 landscape（横向）。")
    page["margin_top_cm"] = _check_number(page["margin_top_cm"], "上页边距（厘米）", 0.5, 10.0)
    page["margin_bottom_cm"] = _check_number(page["margin_bottom_cm"], "下页边距（厘米）", 0.5, 10.0)
    page["margin_left_cm"] = _check_number(page["margin_left_cm"], "左页边距（厘米）", 0.5, 10.0)
    page["margin_right_cm"] = _check_number(page["margin_right_cm"], "右页边距（厘米）", 0.5, 10.0)

    paper_w, paper_h = PAPER_SIZES_CM[page["paper"]]
    if page["orientation"] == "landscape":
        paper_w, paper_h = paper_h, paper_w
    if page["margin_left_cm"] + page["margin_right_cm"] >= paper_w - 4.0:
        raise ToolError("左右页边距过大，正文可用宽度至少需要保留 4 厘米。")
    if page["margin_top_cm"] + page["margin_bottom_cm"] >= paper_h - 4.0:
        raise ToolError("上下页边距过大，正文可用高度至少需要保留 4 厘米。")

    # Fonts
    if "fonts" in overrides:
        fonts_in = overrides["fonts"]
        if not isinstance(fonts_in, dict):
            raise ToolError("fonts 配置必须为对象。")
        unknown = set(fonts_in) - set(config["fonts"])
        if unknown:
            raise ToolError("字体配置存在未知项：" + "、".join(sorted(unknown)))
        config["fonts"].update(fonts_in)

    for key, label in (("chinese", "中文字体"), ("western", "西文字体")):
        value = str(config["fonts"].get(key) or "").strip()
        if not value or len(value) > 100:
            raise ToolError(f"{label}不能为空且长度不超过 100 字符。")
        config["fonts"][key] = value

    # Document typography
    if "document" in overrides:
        doc_in = overrides["document"]
        if not isinstance(doc_in, dict):
            raise ToolError("document 配置必须为对象。")
        doc_in = _translate_keys(doc_in, _LEGACY_DOCUMENT_KEYS)
        unknown = set(doc_in) - set(config["document"])
        if unknown:
            raise ToolError("正文与标题配置存在未知项：" + "、".join(sorted(unknown)))
        if "heading_style_map" in doc_in:
            raw_map = doc_in["heading_style_map"]
            if not isinstance(raw_map, dict):
                raise ToolError("heading_style_map 必须为对象。")
            merged_map = dict(config["document"]["heading_style_map"])
            for k, v in raw_map.items():
                sk = str(k)
                if sk not in ("1", "2", "3", "4", "5", "6"):
                    raise ToolError(f"标题映射仅支持 1 到 6 级，不支持：{k}")
                merged_map[sk] = int(_check_number(v, f"#{sk} 标题映射级别", 1, 6))
            doc_in = {**doc_in, "heading_style_map": merged_map}
        config["document"].update(doc_in)

    doc = config["document"]
    doc["heading_font_size"] = _check_number(doc["heading_font_size"], "标题字号（磅）", 1, 72)
    if not isinstance(doc["heading_bold"], bool):
        raise ToolError("标题加粗设置必须为布尔值。")
    doc["heading_space_before"] = _check_number(doc["heading_space_before"], "标题段前（磅）", 0, 200)
    doc["heading_space_after"] = _check_number(doc["heading_space_after"], "标题段后（磅）", 0, 200)
    doc["heading_first_line_indent"] = _check_number(doc["heading_first_line_indent"], "标题首行缩进（磅）", 0, 200)
    if doc["heading_line_spacing"] not in ("single", "1.5", "exactly"):
        raise ToolError("标题行距模式仅支持 single、1.5 或 exactly。")
    doc["heading_line_spacing_pt"] = _check_number(doc["heading_line_spacing_pt"], "标题固定行距（磅）", 1, 100)

    doc["body_font_size"] = _check_number(doc["body_font_size"], "正文字号（磅）", 1, 72)
    doc["body_first_line_indent_chars"] = _check_number(doc["body_first_line_indent_chars"], "正文首行缩进（字符）", 0, 20)
    if doc["body_line_spacing"] not in ("single", "1.5", "exactly"):
        raise ToolError("正文行距模式仅支持 single、1.5 或 exactly。")
    doc["body_line_spacing_pt"] = _check_number(doc["body_line_spacing_pt"], "正文固定行距（磅）", 1, 100)
    doc["body_space_before"] = _check_number(doc["body_space_before"], "正文段前（磅）", 0, 200)
    doc["body_space_after"] = _check_number(doc["body_space_after"], "正文段后（磅）", 0, 200)

    doc["code_font_size"] = _check_number(doc["code_font_size"], "代码字号（磅）", 1, 72)
    doc["code_line_spacing_pt"] = _check_number(doc["code_line_spacing_pt"], "代码固定行距（磅）", 1, 100)

    # Table typography
    if "table" in overrides:
        table_in = overrides["table"]
        if not isinstance(table_in, dict):
            raise ToolError("table 配置必须为对象。")
        table_in = _translate_keys(table_in, _LEGACY_TABLE_KEYS)
        unknown = set(table_in) - set(config["table"])
        if unknown:
            raise ToolError("表格配置存在未知项：" + "、".join(sorted(unknown)))
        config["table"].update(table_in)

    table = config["table"]
    table["font_size"] = _check_number(table["font_size"], "表格字号（磅）", 1, 72)
    if not isinstance(table["header_bold"], bool):
        raise ToolError("表头加粗设置必须为布尔值。")
    table["top_padding"] = _check_number(table["top_padding"], "表格上边距（磅）", 0, 50)
    table["bottom_padding"] = _check_number(table["bottom_padding"], "表格下边距（磅）", 0, 50)
    table["left_padding"] = _check_number(table["left_padding"], "表格左边距（磅）", 0, 50)
    table["right_padding"] = _check_number(table["right_padding"], "表格右边距（磅）", 0, 50)
    table["minimum_column_width_cm"] = _check_number(table["minimum_column_width_cm"], "表格最低列宽（厘米）", 0.1, 20)
    table["column_load_exponent"] = _check_number(table["column_load_exponent"], "列宽文字量倾向", 0.1, 3.0)

    return config


def load_markdown_config(path: str | Path | None = None) -> dict[str, Any]:
    if not path:
        return normalize_markdown_config()
    try:
        values = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ToolError(f"排版配置文件读取失败：{exc}") from exc
    return normalize_markdown_config(values)


@dataclass
class FigureSettings:
    line_spacing: float = 1.5
    caption_line_spacing: float = 1.5
    caption_font: str | None = None
    caption_font_size_pt: float | None = None
    max_width_cm: float | None = None
    max_height_cm: float | None = None
    caption_space_after_pt: float = 6.0
    recursive_images: bool = True
    figures: dict[str, dict[str, float]] = field(default_factory=dict)

    def validate(self) -> "FigureSettings":
        for name in ("line_spacing", "caption_line_spacing"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or not 1 <= value <= 3
            ):
                raise ToolError(f"{name} 必须在 1 到 3 之间。")
        for name in ("max_width_cm", "max_height_cm", "caption_font_size_pt"):
            value = getattr(self, name)
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ToolError(f"{name} 必须为正数或 null。")
        if not isinstance(self.caption_font, (str, type(None))):
            raise ToolError("caption_font 必须为字体名称或 null。")
        if isinstance(self.caption_font, str):
            self.caption_font = self.caption_font.strip() or None
        value = self.caption_space_after_pt
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ToolError("caption_space_after_pt 必须是非负数。")
        if not isinstance(self.recursive_images, bool) or not isinstance(self.figures, dict):
            raise ToolError("recursive_images 必须为布尔值，figures 必须为对象。")
        for number, overrides in self.figures.items():
            if not isinstance(overrides, dict) or set(overrides) - {"max_width_cm", "max_height_cm"}:
                raise ToolError(f"图片 {number} 只支持 max_width_cm、max_height_cm 两项覆盖设置。")
            for name, val in overrides.items():
                if (
                    isinstance(val, bool)
                    or not isinstance(val, (int, float))
                    or not math.isfinite(val)
                    or val <= 0
                ):
                    raise ToolError(f"图片 {number} 的 {name} 必须为正数。")
        return self


def validate_figure_settings_dict(values: dict[str, Any] | None) -> FigureSettings:
    if values is None:
        return FigureSettings()
    if not isinstance(values, dict) or set(values) - set(FigureSettings.__dataclass_fields__):
        raise ToolError("插图格式设置包含无法识别的项目。")
    try:
        return FigureSettings(**values).validate()
    except TypeError as exc:
        raise ToolError("插图格式设置无效。") from exc


def load_figure_settings(path: str | Path | None = None) -> FigureSettings:
    if not path:
        return FigureSettings()
    try:
        values = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ToolError(f"插图配置文件读取失败：{exc}") from exc
    return validate_figure_settings_dict(values)
