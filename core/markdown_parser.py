"""Markdown cleaning and block parser compatible with figure placeholder markers."""
from __future__ import annotations

import re
import unicodedata
from typing import Any

FIGURE_MARKER_PATTERN = re.compile(r"^【\s*此处插入图\s*(\d+(?:\.\d+)+)\s+(.+?)\s*】$")
_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
_HR_RE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,})$")
_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")


def normalize_line_breaks(text: str | None) -> str:
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")


def trim_outer_pipes(line: str | None) -> str:
    text = str(line or "").strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return text


def split_markdown_row(line: str | None) -> list[str]:
    text = trim_outer_pipes(line)
    cells: list[str] = []
    current: list[str] = []
    in_code_span = False
    i = 0
    length = len(text)

    while i < length:
        ch = text[i]
        if ch == "\\" and i + 1 < length and text[i + 1] == "|":
            current.append("|")
            i += 2
            continue
        if ch == "`":
            in_code_span = not in_code_span
            current.append(ch)
            i += 1
            continue
        if ch == "|" and not in_code_span:
            cells.append("".join(current).strip())
            current = []
            i += 1
            continue
        current.append(ch)
        i += 1

    cells.append("".join(current).strip())
    return cells


def is_separator_row(cells: list[str]) -> bool:
    if not cells:
        return False
    return all(_SEPARATOR_CELL_RE.match(re.sub(r"\s", "", str(cell))) is not None for cell in cells)


def looks_like_pipe_row(line: str | None) -> bool:
    raw = str(line or "")
    return "|" in raw and len(split_markdown_row(raw)) >= 2


def is_horizontal_rule(line: str | None) -> bool:
    return _HR_RE.match(re.sub(r"\s", "", str(line or ""))) is not None


def is_fence(line: str | None) -> bool:
    return _FENCE_RE.match(str(line or "")) is not None


def clean_inline_markdown(value: str | None) -> str:
    text = str(value or "")
    # Images degrade to alt text; links keep display text.
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"~~(.*?)~~", r"\1", text)
    text = re.sub(r"(\*\*|__)(.*?)\1", r"\2", text)
    text = re.sub(r"(\*|_)(.*?)\1", r"\2", text)
    text = re.sub(r"\\([\\`*{}\[\]()#+.!_~>|-])", r"\1", text)
    return text.strip()


def visual_length(text: str | None) -> int:
    value = str(text or "")
    total = 0
    for ch in value:
        code = ord(ch)
        if code > 255 or (0x2E80 <= code <= 0x9FFF) or (0xFF00 <= code <= 0xFFEF):
            total += 2
        else:
            total += 1
    return total


def is_figure_marker(text: str) -> bool:
    normalized = unicodedata.normalize("NFKC", str(text or "")).strip()
    return FIGURE_MARKER_PATTERN.fullmatch(normalized) is not None


def _parse_table(lines: list[str], start_index: int) -> tuple[dict[str, Any], int]:
    header = split_markdown_row(lines[start_index])
    separator = split_markdown_row(lines[start_index + 1])
    rows: list[list[str]] = [header]
    column_count = max(len(header), len(separator))
    index = start_index + 2

    while index < len(lines):
        line = str(lines[index] or "").strip()
        if not line or not looks_like_pipe_row(line):
            break
        row = split_markdown_row(line)
        if not is_separator_row(row):
            rows.append(row)
        index += 1

    for row in rows:
        column_count = max(column_count, len(row))

    cleaned_rows: list[list[str]] = []
    column_loads = [0] * column_count
    for row in rows:
        padded = list(row) + [""] * (column_count - len(row))
        cleaned = [clean_inline_markdown(cell) for cell in padded]
        for col_index, cell_text in enumerate(cleaned):
            column_loads[col_index] += visual_length(cell_text)
        cleaned_rows.append(cleaned)

    return (
        {
            "type": "table",
            "rows": cleaned_rows,
            "raw_rows": rows,
            "column_count": column_count,
            "column_loads": column_loads,
        },
        index,
    )


def parse_markdown(markdown: str) -> list[dict[str, Any]]:
    """Parse Markdown into headings, body paragraphs, code lines, and tables."""
    lines = normalize_line_breaks(markdown).split("\n")
    blocks: list[dict[str, Any]] = []
    in_fence = False
    i = 0

    while i < len(lines):
        raw_line = str(lines[i] or "")
        line = raw_line.strip()

        if is_fence(line):
            in_fence = not in_fence
            i += 1
            continue

        if in_fence:
            if line:
                blocks.append({"type": "code", "text": re.sub(r"^\s{0,3}", "", raw_line)})
            i += 1
            continue

        if not line or is_horizontal_rule(line):
            i += 1
            continue

        if (
            i + 1 < len(lines)
            and looks_like_pipe_row(line)
            and is_separator_row(split_markdown_row(lines[i + 1]))
        ):
            table_block, next_index = _parse_table(lines, i)
            blocks.append(table_block)
            i = next_index
            continue

        heading_match = _HEADING_RE.match(line)
        if heading_match:
            blocks.append(
                {
                    "type": "heading",
                    "level": len(heading_match.group(1)),
                    "text": clean_inline_markdown(heading_match.group(2)),
                    "inline": heading_match.group(2),
                }
            )
            i += 1
            continue

        body = re.sub(r"^>\s?", "", line)
        body = re.sub(r"^[-*+]\s+", "", body)
        body = re.sub(r"^\[[ xX]\]\s+", "", body)
        inline = body
        body = clean_inline_markdown(body)
        if body or inline.startswith("!["):
            block: dict[str, Any] = {"type": "body", "text": body}
            block["inline"] = inline
            item = re.match(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(.+)", raw_line.expandtabs(4))
            if item:
                block["list"] = (min(8, len(item[1]) // 2), item[2])
                block["inline"] = re.sub(r"^\[([ xX])\]\s+", lambda m: "☐ " if m[1] == " " else "☑ ", item[3])
            elif line.startswith(">"):
                block["quote"] = True
            if is_figure_marker(body):
                block["is_figure_marker"] = True
            blocks.append(block)
        i += 1

    return blocks


def parse_markdown_documents(sources: list[str]) -> list[dict[str, Any]]:
    """Parse and concatenate one or more Markdown sources in order."""
    blocks: list[dict[str, Any]] = []
    for source in sources:
        if source and str(source).strip():
            blocks.extend(parse_markdown(source))
    return blocks
