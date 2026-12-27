"""Pure standard-library Transitional DOCX builder for formatted Markdown."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from .config import PAPER_SIZES_CM, ToolError, normalize_markdown_config
from .markdown_parser import parse_markdown_documents

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML_NS = "http://www.w3.org/XML/1998/namespace"
PR_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"

ET.register_namespace("w", W_NS)
ET.register_namespace("r", R_NS)

_INVALID_XML_CHARS = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]")


def _q(ns: str, name: str) -> str:
    return f"{{{ns}}}{name}"


def _w(name: str, **attrs: Any) -> ET.Element:
    return ET.Element(_q(W_NS, name), {_q(W_NS, k): str(v) for k, v in attrs.items()})


def _sanitize_text(text: str) -> str:
    return _INVALID_XML_CHARS.sub("", str(text or ""))


def _cm_to_twips(cm: float) -> int:
    return round(float(cm) * 1440.0 / 2.54)


def _cm_to_pt(cm: float) -> float:
    return float(cm) * 28.3464567


def _pt_to_twips(pt: float) -> int:
    return round(float(pt) * 20.0)


def _pt_to_half_points(pt: float) -> int:
    return round(float(pt) * 2.0)


def _page_dimensions_cm(page: dict[str, Any]) -> tuple[float, float]:
    width_cm, height_cm = PAPER_SIZES_CM[page["paper"]]
    if page["orientation"] == "landscape":
        return height_cm, width_cm
    return width_cm, height_cm


def _usable_width_cm(page: dict[str, Any]) -> float:
    width_cm, _ = _page_dimensions_cm(page)
    return width_cm - float(page["margin_left_cm"]) - float(page["margin_right_cm"])


def _compute_column_widths_twips(
    column_loads: list[int],
    usable_width_cm: float,
    table_config: dict[str, Any],
) -> list[int]:
    column_count = len(column_loads)
    if column_count == 0:
        return []

    usable_pt = _cm_to_pt(usable_width_cm)
    usable_twips = _cm_to_twips(usable_width_cm)
    min_width_pt = _cm_to_pt(max(0.1, float(table_config["minimum_column_width_cm"])))
    if min_width_pt * column_count > usable_pt * 0.9:
        min_width_pt = max(20.0, usable_pt * 0.9 / column_count)

    remaining_pt = max(0.0, usable_pt - min_width_pt * column_count)
    exponent = float(table_config["column_load_exponent"])
    weights = [max(1.0, float(load)) ** exponent for load in column_loads]
    total_weight = sum(weights)

    widths_twips: list[int] = []
    for weight in weights:
        col_pt = min_width_pt + (remaining_pt * weight / total_weight if total_weight > 0 else 0.0)
        widths_twips.append(max(240, round(col_pt * 20.0)))

    # Keep sum exact to avoid horizontal overflow in WPS/Word.
    diff = usable_twips - sum(widths_twips)
    if widths_twips and diff != 0:
        widest = max(range(len(widths_twips)), key=lambda idx: widths_twips[idx])
        widths_twips[widest] = max(240, widths_twips[widest] + diff)
    return widths_twips


def _spacing_element(
    mode: str,
    exact_pt: float,
    before_pt: float,
    after_pt: float,
) -> ET.Element:
    attrs: dict[str, Any] = {
        "before": _pt_to_twips(before_pt),
        "after": _pt_to_twips(after_pt),
        "beforeAutospacing": "0",
        "afterAutospacing": "0",
    }
    if mode == "exactly":
        attrs["line"] = _pt_to_twips(exact_pt)
        attrs["lineRule"] = "exact"
    elif mode == "1.5":
        attrs["line"] = "360"
        attrs["lineRule"] = "auto"
    else:
        attrs["line"] = "240"
        attrs["lineRule"] = "auto"
    return _w("spacing", **attrs)


def _run_properties(fonts: dict[str, str], size_pt: float, bold: bool = False) -> ET.Element:
    rpr = _w("rPr")
    rpr.append(
        _w(
            "rFonts",
            ascii=fonts["western"],
            hAnsi=fonts["western"],
            eastAsia=fonts["chinese"],
            cs=fonts["western"],
        )
    )
    if bold:
        rpr.append(_w("b"))
        rpr.append(_w("bCs"))
    else:
        rpr.append(_w("b", val="0"))
        rpr.append(_w("bCs", val="0"))
    half_pt = _pt_to_half_points(size_pt)
    rpr.append(_w("sz", val=half_pt))
    rpr.append(_w("szCs", val=half_pt))
    return rpr


def _make_text_run(text: str, fonts: dict[str, str], size_pt: float, bold: bool = False) -> ET.Element:
    run = _w("r")
    run.append(_run_properties(fonts, size_pt, bold=bold))
    t = _w("t")
    cleaned = _sanitize_text(text)
    if cleaned != cleaned.strip() or "  " in cleaned:
        t.set(_q(XML_NS, "space"), "preserve")
    t.text = cleaned
    run.append(t)
    return run


def _make_heading_paragraph(block: dict[str, Any], config: dict[str, Any]) -> ET.Element:
    doc_cfg = config["document"]
    fonts = config["fonts"]
    mapped_level = int(doc_cfg["heading_style_map"].get(str(block["level"]), 6))
    mapped_level = max(1, min(6, mapped_level))

    p = _w("p")
    ppr = _w("pPr")
    ppr.append(_w("pStyle", val=f"Heading{mapped_level}"))
    ppr.append(_w("keepNext"))
    ppr.append(_w("keepLines"))
    ppr.append(
        _spacing_element(
            doc_cfg["heading_line_spacing"],
            doc_cfg["heading_line_spacing_pt"],
            doc_cfg["heading_space_before"],
            doc_cfg["heading_space_after"],
        )
    )
    indent_twips = _pt_to_twips(doc_cfg["heading_first_line_indent"])
    ppr.append(_w("ind", firstLine=indent_twips, firstLineChars="0"))
    p.append(ppr)
    p.append(
        _make_text_run(
            block["text"],
            fonts,
            doc_cfg["heading_font_size"],
            bold=bool(doc_cfg["heading_bold"]),
        )
    )
    return p


def _make_body_paragraph(block: dict[str, Any], config: dict[str, Any]) -> ET.Element:
    doc_cfg = config["document"]
    fonts = config["fonts"]
    indent_chars = float(doc_cfg["body_first_line_indent_chars"])
    indent_twips = round(indent_chars * float(doc_cfg["body_font_size"]) * 20.0)

    p = _w("p")
    ppr = _w("pPr")
    ppr.append(_w("pStyle", val="Normal"))
    ppr.append(
        _spacing_element(
            doc_cfg["body_line_spacing"],
            doc_cfg["body_line_spacing_pt"],
            doc_cfg["body_space_before"],
            doc_cfg["body_space_after"],
        )
    )
    ppr.append(_w("ind", firstLine=indent_twips, firstLineChars=round(indent_chars * 100)))
    p.append(ppr)
    p.append(_make_text_run(block["text"], fonts, doc_cfg["body_font_size"], bold=False))
    return p


def _make_code_paragraph(block: dict[str, Any], config: dict[str, Any]) -> ET.Element:
    doc_cfg = config["document"]
    fonts = config["fonts"]

    p = _w("p")
    ppr = _w("pPr")
    ppr.append(_w("pStyle", val="Normal"))
    ppr.append(_spacing_element("exactly", doc_cfg["code_line_spacing_pt"], 0.0, 0.0))
    ppr.append(_w("ind", firstLine="0", firstLineChars="0"))
    p.append(ppr)
    p.append(_make_text_run(block["text"], fonts, doc_cfg["code_font_size"], bold=False))
    return p


def _make_table(block: dict[str, Any], config: dict[str, Any]) -> ET.Element:
    table_cfg = config["table"]
    fonts = config["fonts"]
    usable_cm = _usable_width_cm(config["page"])
    col_widths = _compute_column_widths_twips(block["column_loads"], usable_cm, table_cfg)
    total_width = sum(col_widths)

    tbl = _w("tbl")
    tbl_pr = _w("tblPr")
    tbl_pr.append(_w("tblStyle", val="TableGrid"))
    tbl_pr.append(_w("tblW", w=total_width, type="dxa"))
    tbl_pr.append(_w("jc", val="center"))
    borders = _w("tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        borders.append(_w(edge, val="single", sz="4", space="0", color="auto"))
    tbl_pr.append(borders)
    tbl_pr.append(_w("tblLayout", type="fixed"))
    cell_mar = _w("tblCellMar")
    cell_mar.append(_w("top", w=_pt_to_twips(table_cfg["top_padding"]), type="dxa"))
    cell_mar.append(_w("left", w=_pt_to_twips(table_cfg["left_padding"]), type="dxa"))
    cell_mar.append(_w("bottom", w=_pt_to_twips(table_cfg["bottom_padding"]), type="dxa"))
    cell_mar.append(_w("right", w=_pt_to_twips(table_cfg["right_padding"]), type="dxa"))
    tbl_pr.append(cell_mar)
    tbl.append(tbl_pr)

    grid = _w("tblGrid")
    for width in col_widths:
        grid.append(_w("gridCol", w=width))
    tbl.append(grid)

    for row_index, row in enumerate(block["rows"]):
        tr = _w("tr")
        tr_pr = _w("trPr")
        tr_pr.append(_w("jc", val="center"))
        if row_index == 0:
            tr_pr.append(_w("tblHeader"))
        tr.append(tr_pr)

        is_header = row_index == 0 and bool(table_cfg["header_bold"])
        for col_index, cell_text in enumerate(row):
            tc = _w("tc")
            tc_pr = _w("tcPr")
            tc_pr.append(_w("tcW", w=col_widths[col_index], type="dxa"))
            tc_pr.append(_w("vAlign", val="center"))
            tc.append(tc_pr)

            p = _w("p")
            ppr = _w("pPr")
            ppr.append(_w("pStyle", val="Normal"))
            ppr.append(_spacing_element("single", 0.0, 0.0, 0.0))
            ppr.append(_w("ind", left="0", right="0", firstLine="0", firstLineChars="0"))
            ppr.append(_w("jc", val="center"))
            p.append(ppr)
            if cell_text:
                p.append(_make_text_run(cell_text, fonts, table_cfg["font_size"], bold=is_header))
            tc.append(p)
            tr.append(tc)
        tbl.append(tr)

    return tbl


def _build_section_properties(page: dict[str, Any]) -> ET.Element:
    width_cm, height_cm = _page_dimensions_cm(page)
    sect = _w("sectPr")
    pg_sz_attrs: dict[str, Any] = {
        "w": _cm_to_twips(width_cm),
        "h": _cm_to_twips(height_cm),
    }
    if page["orientation"] == "landscape":
        pg_sz_attrs["orient"] = "landscape"
    sect.append(_w("pgSz", **pg_sz_attrs))
    sect.append(
        _w(
            "pgMar",
            top=_cm_to_twips(page["margin_top_cm"]),
            right=_cm_to_twips(page["margin_right_cm"]),
            bottom=_cm_to_twips(page["margin_bottom_cm"]),
            left=_cm_to_twips(page["margin_left_cm"]),
            header="851",
            footer="992",
            gutter="0",
        )
    )
    sect.append(_w("cols", space="425"))
    sect.append(_w("docGrid", type="lines", linePitch="312"))
    return sect


def _build_styles_xml(config: dict[str, Any]) -> bytes:
    fonts = config["fonts"]
    doc_cfg = config["document"]
    styles = _w("styles")

    doc_defaults = _w("docDefaults")
    rpr_default = _w("rPrDefault")
    rpr_default.append(_run_properties(fonts, doc_cfg["body_font_size"], bold=False))
    doc_defaults.append(rpr_default)
    ppr_default = _w("pPrDefault")
    ppr_default.append(_w("pPr"))
    doc_defaults.append(ppr_default)
    styles.append(doc_defaults)

    # Normal style (marked default=1 so figure_inserter picks it up automatically)
    normal = _w("style", type="paragraph", default="1", styleId="Normal")
    normal.append(_w("name", val="Normal"))
    normal.append(_w("qFormat"))
    normal.append(_run_properties(fonts, doc_cfg["body_font_size"], bold=False))
    styles.append(normal)

    # Heading 1 .. Heading 6 with outlineLvl 0 .. 5 so WPS/Word TOC works out of the box
    for level in range(1, 7):
        heading = _w("style", type="paragraph", styleId=f"Heading{level}")
        heading.append(_w("name", val=f"heading {level}"))
        heading.append(_w("basedOn", val="Normal"))
        heading.append(_w("next", val="Normal"))
        heading.append(_w("qFormat"))
        hppr = _w("pPr")
        hppr.append(_w("keepNext"))
        hppr.append(_w("keepLines"))
        hppr.append(_w("outlineLvl", val=str(level - 1)))
        heading.append(hppr)
        heading.append(
            _run_properties(
                fonts,
                doc_cfg["heading_font_size"],
                bold=bool(doc_cfg["heading_bold"]),
            )
        )
        styles.append(heading)

    # Table styles
    tbl_normal = _w("style", type="table", default="1", styleId="TableNormal")
    tbl_normal.append(_w("name", val="Normal Table"))
    styles.append(tbl_normal)

    tbl_grid = _w("style", type="table", styleId="TableGrid")
    tbl_grid.append(_w("name", val="Table Grid"))
    tbl_grid.append(_w("basedOn", val="TableNormal"))
    styles.append(tbl_grid)

    return b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + ET.tostring(styles, encoding="utf-8")


def _build_settings_xml() -> bytes:
    settings = _w("settings")
    settings.append(_w("defaultTabStop", val="420"))
    settings.append(_w("characterSpacingControl", val="compressPunctuation"))
    return b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + ET.tostring(settings, encoding="utf-8")


def _build_content_types_xml() -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Types xmlns="{CT_NS}">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
        "</Types>"
    ).encode("utf-8")


def _build_root_rels_xml() -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PR_NS}">'
        f'<Relationship Id="rId1" Type="{R_NS}/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    ).encode("utf-8")


def _build_document_rels_xml() -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PR_NS}">'
        f'<Relationship Id="rId1" Type="{R_NS}/styles" Target="styles.xml"/>'
        f'<Relationship Id="rId2" Type="{R_NS}/settings" Target="settings.xml"/>'
        "</Relationships>"
    ).encode("utf-8")


def _make_spacer_paragraph(config: dict[str, Any]) -> ET.Element:
    """Blank single-spaced separator paragraph (outlineLvl=9 so it never enters TOC)."""
    p = _w("p")
    ppr = _w("pPr")
    ppr.append(_w("pStyle", val="Normal"))
    ppr.append(_spacing_element("single", 0.0, 0.0, 0.0))
    ppr.append(_w("ind", left="0", right="0", firstLine="0", firstLineChars="0"))
    ppr.append(_w("outlineLvl", val="9"))
    ppr.append(_run_properties(config["fonts"], 8.0, bold=False))
    p.append(ppr)
    return p


def build_docx_bytes(
    markdown_sources: str | list[str],
    config: dict[str, Any] | None = None,
    *,
    plain: bool = False,
) -> tuple[bytes, dict[str, Any]]:
    """Convert Markdown or plain text into a formatted Transitional DOCX byte stream + stats."""
    active_config = normalize_markdown_config(config)
    sources = [markdown_sources] if isinstance(markdown_sources, str) else list(markdown_sources)
    if plain:
        blocks = [
            {"type": "paragraph", "text": line}
            for source in sources for line in source.splitlines() if line.strip()
        ]
        if not blocks:
            raise ToolError("请输入非空文本。")
    else:
        blocks = parse_markdown_documents(sources)
    if not blocks:
        raise ToolError("没有识别到可排版的 Markdown 内容，请检查输入文本或文件。")

    document = ET.Element(_q(W_NS, "document"))
    body = _w("body")
    document.append(body)

    heading_count = 0
    paragraph_count = 0
    code_count = 0
    table_count = 0
    figure_marker_count = 0
    spacer_count = 0
    prev_block: dict[str, Any] | None = None

    for block in blocks:
        kind = block["type"]
        if prev_block is not None:
            prev_is_table = prev_block["type"] == "table"
            prev_is_fig = bool(prev_block.get("is_figure_marker"))
            curr_is_table = kind == "table"
            curr_is_fig = bool(block.get("is_figure_marker"))
            if (prev_is_table and curr_is_fig) or (prev_is_fig and curr_is_table) or (prev_is_table and curr_is_table):
                body.append(_make_spacer_paragraph(active_config))
                spacer_count += 1

        if kind == "heading":
            body.append(_make_heading_paragraph(block, active_config))
            heading_count += 1
        elif kind == "code":
            body.append(_make_code_paragraph(block, active_config))
            code_count += 1
        elif kind == "table":
            body.append(_make_table(block, active_config))
            table_count += 1
        else:
            body.append(_make_body_paragraph(block, active_config))
            paragraph_count += 1
            if block.get("is_figure_marker"):
                figure_marker_count += 1
        prev_block = block

    # Ensure document ends with a paragraph if the last block was a table (WPS/Word best practice)
    if blocks[-1]["type"] == "table":
        body.append(_make_spacer_paragraph(active_config))

    body.append(_build_section_properties(active_config["page"]))

    document_xml = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + ET.tostring(
        document, encoding="utf-8"
    )

    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _build_content_types_xml())
        archive.writestr("_rels/.rels", _build_root_rels_xml())
        archive.writestr("word/_rels/document.xml.rels", _build_document_rels_xml())
        archive.writestr("word/styles.xml", _build_styles_xml(active_config))
        archive.writestr("word/settings.xml", _build_settings_xml())
        archive.writestr("word/document.xml", document_xml)

    stats = {
        "block_count": len(blocks),
        "heading_count": heading_count,
        "paragraph_count": paragraph_count,
        "code_count": code_count,
        "table_count": table_count,
        "figure_marker_count": figure_marker_count,
        "spacer_count": spacer_count,
        "page": dict(active_config["page"]),
    }
    return buffer.getvalue(), stats


def build_docx_file(
    markdown_sources: str | list[str],
    output_path: str | Path,
    config: dict[str, Any] | None = None,
    overwrite: bool = False,
    *,
    plain: bool = False,
) -> dict[str, Any]:
    """Write formatted DOCX to disk and return build statistics."""
    target = Path(output_path).expanduser().resolve()
    if target.suffix.lower() != ".docx":
        raise ToolError("输出文件必须以 .docx 结尾。")
    if target.exists() and not overwrite:
        raise ToolError("输出文件已存在，请更换文件名或允许覆盖。")
    target.parent.mkdir(parents=True, exist_ok=True)
    data, stats = build_docx_bytes(markdown_sources, config, plain=plain)
    target.write_bytes(data)
    stats["output"] = str(target)
    return stats
