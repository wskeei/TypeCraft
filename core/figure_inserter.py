"""Local DOCX byte-preserving figure insertion engine. Only Python standard library required."""
from __future__ import annotations

import copy
from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from xml.parsers import expat
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
import zlib

from .config import FigureSettings, ToolError

ENGINE_VERSION = "1.2.0"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
}
for _prefix, _uri in NS.items():
    ET.register_namespace(_prefix, _uri)


def q(prefix: str, name: str) -> str:
    return "{" + NS[prefix] + "}" + name


def el(prefix: str, name: str, attrs: dict | None = None, **values) -> ET.Element:
    return ET.Element(
        q(prefix, name),
        {**(attrs or {}), **{q(prefix, k): str(v) for k, v in values.items()}},
    )


def normal(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def title_key(text: str) -> str:
    return re.sub(r"[\s_]+", "", normal(text)).casefold()


MARKER = re.compile(r"^【\s*此处插入图\s*(\d+(?:\.\d+)+)\s+(.+?)\s*】$")
FILENAME = re.compile(r"^(?:图\s*)?(\d+(?:\.\d+)+)[\s_\-]+(.+)$")


@dataclass
class Span:
    name: str
    start: int
    tag_end: int
    parent: "Span | None"
    end: int = 0


def tag_end(data: bytes, start: int) -> int:
    quote = None
    for index in range(start, len(data)):
        char = data[index]
        if quote is not None:
            if char == quote:
                quote = None
        elif char in (34, 39):
            quote = char
        elif char == 62:
            return index + 1
    raise ToolError("XML 标签未闭合。")


def parse_xml(data: bytes) -> tuple[ET.Element, list[Span]]:
    """Return semantic nodes and original byte spans without reserializing XML."""
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)\b", data, re.I):
        raise ToolError("文档 XML 包含不支持的实体或 DTD。")
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ToolError("目前只支持 UTF-8 编码的 DOCX XML。") from exc
    declaration = re.match(br"(?:\xef\xbb\xbf)?\s*<\?xml\b([^?]*)\?>", data)
    if declaration:
        encoding = re.search(br"encoding\s*=\s*['\"]([^'\"]+)", declaration[1], re.I)
        if encoding and encoding[1].lower() not in (b"utf-8", b"utf8"):
            raise ToolError("目前只支持 UTF-8 编码的 DOCX XML。")
    parser = expat.ParserCreate(namespace_separator="|")
    stack: list[Span] = []
    spans: list[Span] = []

    def start(name, attrs):
        index = parser.CurrentByteIndex
        span = Span(name, index, tag_end(data, index), stack[-1] if stack else None)
        spans.append(span)
        stack.append(span)

    def end(name):
        span = stack.pop()
        if data[span.start:span.tag_end].rstrip().endswith(b"/>"):
            span.end = span.tag_end
        else:
            span.end = tag_end(data, parser.CurrentByteIndex)

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    try:
        parser.Parse(data, True)
        return ET.fromstring(data), spans
    except (ET.ParseError, expat.ExpatError) as exc:
        raise ToolError(f"文档 XML 无法解析：{exc}") from exc


def append_xml(data: bytes, children: list[ET.Element]) -> bytes:
    """Add child elements while retaining every original byte of existing children."""
    if not children:
        return data
    _, spans = parse_xml(data)
    root = spans[0]
    serialized = []
    for child in children:
        namespace, _, local = (
            child.tag[1:].partition("}") if child.tag.startswith("{") else ("", "", child.tag)
        )
        if namespace in (NS["pr"], NS["ct"]) and not len(child):
            plain = ET.Element(local, {"xmlns": namespace, **child.attrib})
            serialized.append(ET.tostring(plain, encoding="utf-8"))
        else:
            serialized.append(ET.tostring(child, encoding="utf-8"))
    addition = b"".join(serialized)
    opening = data[root.start:root.tag_end]
    if opening.rstrip().endswith(b"/>"):
        cut = opening.rfind(b"/>")
        name = re.match(br"<([^\s/>]+)", opening)[1]
        return (
            data[:root.start]
            + opening[:cut]
            + b">"
            + addition
            + b"</"
            + name
            + b">"
            + data[root.end:]
        )
    closing = data.rfind(b"</", root.tag_end, root.end)
    if closing < 0:
        raise ToolError("XML 根元素缺少结束标签。")
    return data[:closing] + addition + data[closing:]


@dataclass
class Figure:
    number: str
    title: str
    paragraph: ET.Element
    span: Span
    image: Path
    data: bytes
    width_cm: float
    height_cm: float
    spacer_before: bool = False
    spacer_after: bool = False


@dataclass
class Plan:
    source: Path
    image_dir: Path
    settings: FigureSettings
    parts: dict
    infos: list
    zip_comment: bytes
    root: ET.Element
    spans: list
    figures: list[Figure]
    errors: list[str]
    warnings: list[str]
    marker_count: int
    png_count: int
    source_sha256: str

    def report(self) -> dict:
        return {
            "tool_version": ENGINE_VERSION,
            "source": str(self.source),
            "source_sha256": self.source_sha256,
            "image_directory": str(self.image_dir),
            "marker_count": self.marker_count,
            "png_count": self.png_count,
            "matched_count": len(self.figures),
            "errors": self.errors,
            "warnings": self.warnings,
            "figures": [
                {
                    "number": f.number,
                    "title": f.title,
                    "image": str(f.image),
                    "width_cm": round(f.width_cm, 3),
                    "height_cm": round(f.height_cm, 3),
                    "image_sha256": hashlib.sha256(f.data).hexdigest(),
                }
                for f in self.figures
            ],
        }


def png_dimensions(data: bytes) -> tuple[int, int]:
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ToolError("文件不是有效的 PNG 图片。")
    width, height = struct.unpack(">II", data[16:24])
    if not width or not height or not data.endswith(b"IEND\xaeB`\x82"):
        raise ToolError("PNG 图片尺寸无效或文件不完整。")
    pos = 8
    while pos < len(data):
        if pos + 12 > len(data):
            raise ToolError("PNG 数据块不完整。")
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        end = pos + 12 + length
        if end > len(data):
            raise ToolError("PNG 数据块被截断。")
        crc = struct.unpack(">I", data[end - 4:end])[0]
        if zlib.crc32(data[pos + 4:end - 4]) & 0xFFFFFFFF != crc:
            raise ToolError("PNG 数据校验失败。")
        pos = end
    return width, height


def available_space(section: ET.Element | None) -> tuple[float, float]:
    def read(element: str, name: str, default: int) -> int:
        node = section.find(q("w", element)) if section is not None else None
        return int(node.get(q("w", name), default)) if node is not None else default

    width = read("pgSz", "w", 11906)
    height = read("pgSz", "h", 16838)
    width -= read("pgMar", "left", 1440) + read("pgMar", "right", 1440) + read("pgMar", "gutter", 0)
    height -= read("pgMar", "top", 1440) + read("pgMar", "bottom", 1440)
    columns = section.find(q("w", "cols")) if section is not None else None
    if columns is not None:
        count = int(columns.get(q("w", "num"), "1"))
        explicit = [int(c.get(q("w", "w"))) for c in columns if c.get(q("w", "w"))]
        if explicit:
            width = min(width, min(explicit))
        elif count > 1:
            width = (width - int(columns.get(q("w", "space"), "720")) * (count - 1)) / count
    if width <= 0 or height <= 0:
        raise ToolError("文档页面可用尺寸无效。")
    return width * 2.54 / 1440, height * 2.54 / 1440


def make_plan(
    source: str | Path,
    image_dir: str | Path,
    settings: FigureSettings | None = None,
) -> Plan:
    settings = (settings or FigureSettings()).validate()
    source_path = Path(source).expanduser().resolve()
    image_path = Path(image_dir).expanduser().resolve()
    if source_path.suffix.lower() != ".docx" or not source_path.is_file():
        raise ToolError("请选择现有的 .docx 文件。")
    if not image_path.is_dir():
        raise ToolError("图片文件夹不存在。")
    raw_source = source_path.read_bytes()
    try:
        with ZipFile(BytesIO(raw_source)) as archive:
            infos = archive.infolist()
            if len({info.filename for info in infos}) != len(infos):
                raise ToolError("DOCX 内部存在重复的部件名称。")
            parts = {info.filename: archive.read(info.filename) for info in infos}
            comment = archive.comment
    except (BadZipFile, RuntimeError) as exc:
        raise ToolError("无法读取 DOCX；请先在 WPS 中另存为未加密的 .docx。") from exc
    if any("\\" in name for name in parts):
        raise ToolError("DOCX 内部部件路径不规范；请先在 WPS 中另存为 .docx。")
    if any(name.startswith("_xmlsignatures/") for name in parts):
        raise ToolError("文档带有数字签名，插图会使签名失效；请使用无签名副本。")
    for name in ("word/document.xml", "[Content_Types].xml"):
        if name not in parts:
            raise ToolError(f"DOCX 缺少必要部件：{name}")
    root, spans = parse_xml(parts["word/document.xml"])
    if root.tag != q("w", "document"):
        raise ToolError("目前支持常见的 Transitional DOCX；此文件的命名空间不受支持。")
    body = root.find(q("w", "body"))
    if body is None:
        raise ToolError("DOCX 缺少正文。")
    paragraphs = list(root.iter(q("w", "p")))
    paragraph_spans = [span for span in spans if span.name == NS["w"] + "|p"]
    if len(paragraphs) != len(paragraph_spans):
        raise ToolError("段落定位校验失败。")
    files = sorted(
        (image_path.rglob("*") if settings.recursive_images else image_path.iterdir()),
        key=str,
    )
    files = [path for path in files if path.is_file() and path.suffix.lower() == ".png"]
    index: dict[str, list[tuple[Path, str]]] = {}
    for path in files:
        match = FILENAME.fullmatch(normal(path.stem).strip())
        if match:
            index.setdefault(match[1], []).append((path, match[2]))
    blocks = list(body)
    block_indices = {id(child): i for i, child in enumerate(blocks)}
    section_ends = [
        (i, child.find("w:pPr/w:sectPr", NS))
        for i, child in enumerate(blocks)
        if child.tag == q("w", "p") and child.find("w:pPr/w:sectPr", NS) is not None
    ]
    section_ends.append((len(blocks), body.find(q("w", "sectPr"))))

    errors: list[str] = []
    warnings: list[str] = []
    figures: list[Figure] = []
    used: set[Path] = set()
    numbers: set[str] = set()
    marker_count = 0

    for paragraph, span in zip(paragraphs, paragraph_spans):
        text = "".join(node.text or "" for node in paragraph.iter(q("w", "t")))
        if "此处插入图" not in normal(text):
            continue
        marker_count += 1
        match = MARKER.fullmatch(normal(text).strip())
        if not match:
            errors.append(f"标记格式不符合规则，或与正文混在同一段：{text[:120]}")
            continue
        number, title = match[1], " ".join(match[2].split())
        if number in numbers:
            warnings.append(f"编号 {number} 在正文重复出现，将在每个位置插入同一张图片。")
        numbers.add(number)
        if id(paragraph) not in block_indices:
            errors.append(f"图 {number}：标记位于表格、文本框或内容控件中；请改为正文独立段落。")
            continue
        if paragraph.find("w:pPr/w:sectPr", NS) is not None:
            errors.append(f"图 {number}：标记段落同时承载分节符；请将标记放在单独的普通段落。")
            continue
        allowed = {q("w", "pPr"), q("w", "r")}
        if any(child.tag not in allowed for child in paragraph) or any(
            child.tag not in {q("w", "rPr"), q("w", "t")}
            for run in paragraph.findall(q("w", "r"))
            for child in run
        ):
            errors.append(f"图 {number}：标记包含书签、批注、字段、修订或其他特殊对象；请使用普通文本标记。")
            continue
        candidates = index.get(number, [])
        if len(candidates) != 1:
            detail = (
                "没有找到图片"
                if not candidates
                else "存在多个同编号图片："
                + "、".join(str(p.relative_to(image_path)) for p, _ in candidates)
            )
            errors.append(f"图 {number}：{detail}")
            continue
        image, file_title = candidates[0]
        if title_key(title) != title_key(file_title):
            errors.append(f"图 {number}：正文名称“{title}”与文件名称“{file_title}”不一致。")
            continue
        try:
            data = image.read_bytes()
            pixels_w, pixels_h = png_dimensions(data)
            section = next(sec for end, sec in section_ends if end >= block_indices[id(paragraph)])
            width, page_height = available_space(section)
            overrides = settings.figures.get(number, {})
            max_width = overrides.get("max_width_cm", settings.max_width_cm)
            max_height = overrides.get("max_height_cm", settings.max_height_cm)
            caption_pt = settings.caption_font_size_pt or 12
            reserve = max(
                2.0,
                (caption_pt * settings.caption_line_spacing * 2 + settings.caption_space_after_pt + 12)
                * 2.54
                / 72,
            )
            height_limit = (page_height - reserve) / settings.line_spacing
            if max_width is not None:
                width = min(width, max_width)
            if max_height is not None:
                height_limit = min(height_limit, max_height)
            if height_limit <= 0:
                raise ToolError("页面高度不足以容纳图片及图名。")
            scale = min(width / pixels_w, height_limit / pixels_h)
            block_idx = block_indices[id(paragraph)]
            prev_is_table = block_idx > 0 and blocks[block_idx - 1].tag == q("w", "tbl")
            next_is_table = block_idx + 1 < len(blocks) and blocks[block_idx + 1].tag == q("w", "tbl")
            if prev_is_table or next_is_table:
                side = "上下方" if (prev_is_table and next_is_table) else ("上方" if prev_is_table else "下方")
                warnings.append(
                    f"图 {number} 与{side}表格直接相连，已自动插入隔离空行防止遮挡；建议在正文表格与图之间补充过渡说明段落。"
                )
            figures.append(
                Figure(
                    number,
                    title,
                    paragraph,
                    span,
                    image,
                    data,
                    pixels_w * scale,
                    pixels_h * scale,
                    spacer_before=prev_is_table,
                    spacer_after=next_is_table,
                )
            )
            used.add(image)
        except (OSError, ValueError, ToolError) as exc:
            errors.append(f"图 {number}：{exc}")

    if not marker_count:
        errors.append("未找到插图标记。文档可能已插图，或标记不是“【此处插入图 编号 图名】”格式。")
    unused = [str(path.relative_to(image_path)) for path in files if path not in used]
    if unused:
        warnings.append("未使用的 PNG：" + "、".join(unused))
    unknown_overrides = set(settings.figures) - numbers
    if unknown_overrides:
        warnings.append("配置中未在正文出现的编号：" + "、".join(sorted(unknown_overrides)))
    return Plan(
        source_path,
        image_path,
        settings,
        parts,
        infos,
        comment,
        root,
        spans,
        figures,
        errors,
        warnings,
        marker_count,
        len(files),
        hashlib.sha256(raw_source).hexdigest(),
    )


def paragraph_properties(settings: FigureSettings, style: str | None, image: bool = False) -> ET.Element:
    ppr = el("w", "pPr")
    if style:
        ppr.append(el("w", "pStyle", val=style))
    ppr.extend(
        [
            el("w", "keepNext", val="1" if image else "0"),
            el("w", "keepLines", val="1"),
            el("w", "pageBreakBefore", val="0"),
            el("w", "widowControl", val="1"),
        ]
    )
    numbering = el("w", "numPr")
    numbering.append(el("w", "numId", val="0"))
    ppr.append(numbering)
    ppr.append(el("w", "snapToGrid", val="0"))
    spacing = settings.line_spacing if image else settings.caption_line_spacing
    ppr.append(
        el(
            "w",
            "spacing",
            before="120" if image else "0",
            after="60" if image else round(settings.caption_space_after_pt * 20),
            beforeAutospacing="0",
            afterAutospacing="0",
            line=round(spacing * 240),
            lineRule="auto",
        )
    )
    ppr.append(
        el(
            "w",
            "ind",
            left="0",
            right="0",
            leftChars="0",
            rightChars="0",
            firstLine="0",
            firstLineChars="0",
            hanging="0",
            hangingChars="0",
        )
    )
    ppr.append(el("w", "jc", val="center"))
    ppr.append(el("w", "outlineLvl", val="9"))
    return ppr


def run_properties(paragraph: ET.Element, settings: FigureSettings, caption: bool = False) -> ET.Element:
    original = paragraph.find("w:r/w:rPr", NS)
    if original is None:
        original = paragraph.find("w:pPr/w:rPr", NS)
    result = el("w", "rPr")
    for name in ("rFonts", "sz", "szCs", "lang"):
        child = original.find(q("w", name)) if original is not None else None
        if child is not None:
            result.append(copy.deepcopy(child))
    if caption and settings.caption_font:
        existing = result.find(q("w", "rFonts"))
        if existing is not None:
            result.remove(existing)
        result.insert(
            0,
            el(
                "w",
                "rFonts",
                ascii=settings.caption_font,
                hAnsi=settings.caption_font,
                eastAsia=settings.caption_font,
                cs=settings.caption_font,
            ),
        )
    if caption and settings.caption_font_size_pt:
        for name in ("sz", "szCs"):
            existing = result.find(q("w", name))
            if existing is not None:
                result.remove(existing)
            result.append(el("w", name, val=round(settings.caption_font_size_pt * 2)))
    order = ["rFonts", "b", "bCs", "i", "iCs", "vanish", "color", "sz", "szCs", "lang"]
    result.extend(
        [
            el("w", "b", val="0"),
            el("w", "bCs", val="0"),
            el("w", "i", val="0"),
            el("w", "iCs", val="0"),
            el("w", "color", val="000000"),
            el("w", "vanish", val="0"),
        ]
    )
    result[:] = sorted(result, key=lambda child: order.index(child.tag.split("}")[-1]))
    return result


def spacer_paragraph(style: str | None) -> bytes:
    """Blank single-spaced paragraph separating an inline figure from an adjacent table."""
    spacer = el("w", "p")
    ppr = el("w", "pPr")
    if style:
        ppr.append(el("w", "pStyle", val=style))
    ppr.extend(
        [
            el("w", "keepNext", val="0"),
            el("w", "keepLines", val="1"),
            el("w", "pageBreakBefore", val="0"),
            el("w", "widowControl", val="1"),
        ]
    )
    numbering = el("w", "numPr")
    numbering.append(el("w", "numId", val="0"))
    ppr.append(numbering)
    ppr.append(el("w", "snapToGrid", val="0"))
    ppr.append(
        el(
            "w",
            "spacing",
            before="0",
            after="0",
            beforeAutospacing="0",
            afterAutospacing="0",
            line="240",
            lineRule="auto",
        )
    )
    ppr.append(
        el(
            "w",
            "ind",
            left="0",
            right="0",
            leftChars="0",
            rightChars="0",
            firstLine="0",
            firstLineChars="0",
            hanging="0",
            hangingChars="0",
        )
    )
    ppr.append(el("w", "outlineLvl", val="9"))
    rpr = el("w", "rPr")
    rpr.append(el("w", "sz", val="16"))
    rpr.append(el("w", "szCs", val="16"))
    ppr.append(rpr)
    spacer.append(ppr)
    return ET.tostring(spacer, encoding="utf-8")


def image_drawing(width_cm, height_cm, drawing_id, relation_id, filename, number, title):
    drawing = el("w", "drawing")
    inline = el("wp", "inline", attrs={"distT": "0", "distB": "0", "distL": "0", "distR": "0"})
    drawing.append(inline)
    cx, cy = round(width_cm * 360000), round(height_cm * 360000)
    inline.extend(
        [
            el("wp", "extent", attrs={"cx": str(cx), "cy": str(cy)}),
            el("wp", "effectExtent", attrs={"l": "0", "t": "0", "r": "0", "b": "0"}),
            el(
                "wp",
                "docPr",
                attrs={
                    "id": str(drawing_id),
                    "name": f"批量插图 {number}",
                    "descr": f"{number} {title}",
                },
            ),
        ]
    )
    frame = el("wp", "cNvGraphicFramePr")
    frame.append(el("a", "graphicFrameLocks", attrs={"noChangeAspect": "1"}))
    inline.append(frame)
    graphic = el("a", "graphic")
    graphic_data = el("a", "graphicData", attrs={"uri": NS["pic"]})
    graphic.append(graphic_data)
    inline.append(graphic)
    picture = el("pic", "pic")
    graphic_data.append(picture)
    nv = el("pic", "nvPicPr")
    nv.append(el("pic", "cNvPr", attrs={"id": str(drawing_id), "name": filename}))
    nv_pic = el("pic", "cNvPicPr")
    nv_pic.append(el("a", "picLocks", attrs={"noChangeAspect": "1", "noChangeArrowheads": "1"}))
    nv.append(nv_pic)
    picture.append(nv)
    fill = el("pic", "blipFill")
    fill.append(el("a", "blip", attrs={q("r", "embed"): relation_id}))
    stretch = el("a", "stretch")
    stretch.append(el("a", "fillRect"))
    fill.append(stretch)
    picture.append(fill)
    shape = el("pic", "spPr", attrs={"bwMode": "auto"})
    transform = el("a", "xfrm")
    transform.extend(
        [el("a", "off", attrs={"x": "0", "y": "0"}), el("a", "ext", attrs={"cx": str(cx), "cy": str(cy)})]
    )
    geometry = el("a", "prstGeom", attrs={"prst": "rect"})
    geometry.append(el("a", "avLst"))
    shape.extend([transform, geometry])
    picture.append(shape)

    return drawing


def figure_paragraphs(
    figure: Figure,
    settings: FigureSettings,
    style: str | None,
    relation_id: str,
    drawing_id: int,
) -> bytes:
    image = el("w", "p")
    image.append(paragraph_properties(settings, style, image=True))
    run = el("w", "r")
    run.append(run_properties(figure.paragraph, settings))
    image.append(run)
    run.append(image_drawing(figure.width_cm, figure.height_cm, drawing_id, relation_id,
                             figure.image.name, figure.number, figure.title))
    caption = el("w", "p")
    caption.append(paragraph_properties(settings, style))
    caption_run = el("w", "r")
    caption_run.append(run_properties(figure.paragraph, settings, caption=True))
    text = el("w", "t")
    text.text = f"{figure.number} {figure.title}"
    caption_run.append(text)
    caption.append(caption_run)
    prefix = spacer_paragraph(style) if figure.spacer_before else b""
    suffix = spacer_paragraph(style) if figure.spacer_after else b""
    return prefix + ET.tostring(image, encoding="utf-8") + ET.tostring(caption, encoding="utf-8") + suffix


def next_output(source: str | Path) -> Path:
    source_path = Path(source)
    candidate = source_path.with_name(source_path.stem + "_已插图.docx")
    suffix = 2
    while candidate.exists():
        candidate = source_path.with_name(source_path.stem + f"_已插图_{suffix}.docx")
        suffix += 1
    return candidate


def insert(
    plan: Plan,
    output: str | Path | None = None,
    *,
    overwrite: bool = False,
    write_report: bool = True,
    report_dir: str | Path | None = None,
) -> dict:
    if plan.errors:
        raise ToolError("检查未通过，未生成文档：\n" + "\n".join(plan.errors))
    output_path = Path(output).expanduser().resolve() if output else next_output(plan.source)
    if output_path == plan.source:
        raise ToolError("输出文件不能是原文档。")
    if output_path.suffix.lower() != ".docx":
        raise ToolError("输出必须为 .docx 文件。")
    if not output_path.parent.is_dir():
        output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists() and not overwrite:
        raise ToolError("输出文件已存在，请换一个名称或使用 --force 允许覆盖。")
    if hashlib.sha256(plan.source.read_bytes()).hexdigest() != plan.source_sha256:
        raise ToolError("检查后原文档发生了变化，请重新检查。")
    parts = dict(plan.parts)
    style = None
    if "word/styles.xml" in parts:
        styles, _ = parse_xml(parts["word/styles.xml"])
        style = next(
            (
                s.get(q("w", "styleId"))
                for s in styles
                if s.tag == q("w", "style")
                and s.get(q("w", "type")) == "paragraph"
                and s.get(q("w", "default")) == "1"
            ),
            None,
        )
    drawing_id = 1
    for name, data in parts.items():
        if name.startswith("word/") and name.endswith(".xml"):
            other, _ = parse_xml(data)
            for node in other.iter(q("wp", "docPr")):
                try:
                    drawing_id = max(drawing_id, int(node.get("id", "0")) + 1)
                except ValueError:
                    pass
    rel_name = "word/_rels/document.xml.rels"
    rel_bytes = parts.get(
        rel_name,
        b'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="' + NS["pr"].encode() + b'"/>',
    )
    rel_root, _ = parse_xml(rel_bytes)
    relation_ids = {node.get("Id") for node in rel_root}
    rel_additions, media, replacements, media_for_hash, records = [], {}, [], {}, []
    for i, figure in enumerate(plan.figures, 1):
        digest = hashlib.sha256(figure.data).hexdigest()
        if digest in media_for_hash:
            relation_id, media_name = media_for_hash[digest]
        else:
            number = i
            relation_id = f"rIdBatchFigure{number}"
            while relation_id in relation_ids:
                number += 1
                relation_id = f"rIdBatchFigure{number}"
            relation_ids.add(relation_id)
            number = i
            media_name = f"word/media/batch_figure_{number:04d}.png"
            while media_name in parts or media_name in media:
                number += 1
                media_name = f"word/media/batch_figure_{number:04d}.png"
            media[media_name] = figure.data
            rel_additions.append(
                el(
                    "pr",
                    "Relationship",
                    attrs={
                        "Id": relation_id,
                        "Type": NS["r"] + "/image",
                        "Target": media_name.removeprefix("word/"),
                    },
                )
            )
            media_for_hash[digest] = (relation_id, media_name)
        replacement = figure_paragraphs(figure, plan.settings, style, relation_id, drawing_id)
        replacements.append((figure.span.start, figure.span.end, replacement))
        records.append(
            {
                "number": figure.number,
                "relationship_id": relation_id,
                "media_part": media_name,
                "drawing_id": drawing_id,
            }
        )
        drawing_id += 1

    original = parts["word/document.xml"]
    cursor, chunks, preserved_hash = 0, [], hashlib.sha256()
    for start, end, replacement in sorted(replacements):
        unchanged = original[cursor:start]
        chunks.extend([unchanged, replacement])
        preserved_hash.update(unchanged)
        cursor = end
    chunks.append(original[cursor:])
    preserved_hash.update(original[cursor:])
    parts["word/document.xml"] = b"".join(chunks)
    parts[rel_name] = append_xml(rel_bytes, rel_additions)

    types, _ = parse_xml(parts["[Content_Types].xml"])
    png_type = next(
        (node for node in types if node.tag == q("ct", "Default") and node.get("Extension") == "png"),
        None,
    )
    if png_type is not None and png_type.get("ContentType") != "image/png":
        raise ToolError("文档的 PNG 内容类型声明异常。")
    if png_type is None:
        parts["[Content_Types].xml"] = append_xml(
            parts["[Content_Types].xml"],
            [el("ct", "Default", attrs={"Extension": "png", "ContentType": "image/png"})],
        )
    parts.update(media)

    allowed = {"word/document.xml", rel_name, "[Content_Types].xml"}
    preserved_entries = [name for name in plan.parts if name not in allowed]
    if any(parts[name] != plan.parts[name] for name in preserved_entries):
        raise ToolError("非目标部件校验失败，已停止。")
    preserved = [name for name in preserved_entries if not name.endswith("/")]
    modified_root, modified_spans = parse_xml(parts["word/document.xml"])
    if any("此处插入图" in normal("".join(p.itertext())) for p in modified_root.iter(q("w", "p"))):
        raise ToolError("生成后仍存在插图标记，已停止。")

    before_ps = [s for s in plan.spans if s.name == NS["w"] + "|p"]
    after_ps = [s for s in modified_spans if s.name == NS["w"] + "|p"]
    replaced_counts = {
        f.span.start: 2 + int(f.spacer_before) + int(f.spacer_after)
        for f in plan.figures
    }
    out_index, checked_paragraphs = 0, 0
    for span in before_ps:
        if span.start in replaced_counts:
            out_index += replaced_counts[span.start]
        else:
            other = after_ps[out_index]
            if original[span.start:span.end] != parts["word/document.xml"][other.start:other.end]:
                raise ToolError("非插图段落字节校验失败，已停止。")
            checked_paragraphs += 1
            out_index += 1
    if out_index != len(after_ps):
        raise ToolError("生成后的段落数量不符合预期。")

    new_inline = [
        node
        for node in modified_root.iter(q("wp", "inline"))
        if node.find(q("wp", "docPr")) is not None
        and node.find(q("wp", "docPr")).get("name", "").startswith("批量插图 ")
        and int(node.find(q("wp", "docPr")).get("id")) in {r["drawing_id"] for r in records}
    ]
    if len(new_inline) != len(plan.figures):
        raise ToolError("嵌入式图片数量校验失败。")

    report = plan.report()
    report.update(
        {
            "output": str(output_path),
            "inserted_count": len(plan.figures),
            "media_records": records,
            "verification": {
                "non_target_paragraphs_byte_identical": checked_paragraphs,
                "preserved_original_parts": len(preserved),
                "preserved_part_names": preserved,
                "preserved_zip_directory_entries": len(preserved_entries) - len(preserved),
                "non_target_document_bytes_sha256": preserved_hash.hexdigest(),
                "inline_picture_count": len(new_inline),
                "remaining_markers": 0,
                "original_png_bytes_preserved": True,
            },
        }
    )

    descriptor, temp_name = tempfile.mkstemp(prefix=".batch_figures_", suffix=".docx", dir=output_path.parent)
    os.close(descriptor)
    temporary = Path(temp_name)
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
            archive.comment = plan.zip_comment
            for info in plan.infos:
                archive.writestr(info, parts[info.filename])
            for name in parts.keys() - plan.parts.keys():
                archive.writestr(name, parts[name])
        with ZipFile(temporary) as archive:
            if archive.testzip() is not None or any(archive.read(name) != data for name, data in parts.items()):
                raise ToolError("输出 DOCX 的 ZIP 校验失败。")
        if overwrite:
            temporary.replace(output_path)
        else:
            with output_path.open("xb") as destination:
                try:
                    with temporary.open("rb") as source_file:
                        shutil.copyfileobj(source_file, destination)
                except BaseException:
                    destination.close()
                    output_path.unlink(missing_ok=True)
                    raise
    finally:
        temporary.unlink(missing_ok=True)

    if write_report:
        if report_dir is not None:
            report_base = Path(report_dir).expanduser().resolve()
            report_base.mkdir(parents=True, exist_ok=True)
            report_path = report_base / (output_path.stem + ".插图报告.json")
            text_path = report_base / (output_path.stem + ".插图报告.txt")
        else:
            report_path = output_path.with_suffix(".插图报告.json")
            text_path = output_path.with_suffix(".插图报告.txt")
        report["report_json"] = str(report_path)
        report["report_text"] = str(text_path)
        try:
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            text_path.write_text(format_report(report), encoding="utf-8")
        except OSError as exc:
            report["warnings"].append(f"文档已生成，但报告保存失败：{exc}")
    return report


def format_report(report: dict) -> str:
    lines = [
        f"DOCX 批量插图引擎 {ENGINE_VERSION}",
        f"原文档：{report['source']}",
        f"图片文件夹：{report['image_directory']}",
        f"标记 {report['marker_count']} 处 / PNG {report['png_count']} 张 / 匹配 {report['matched_count']} 处",
    ]
    for figure in report["figures"]:
        lines.append(
            f"✓ {figure['number']} {figure['title']} → {Path(figure['image']).name}"
            f"（{figure['width_cm']} × {figure['height_cm']} cm）"
        )
    for message in report["errors"]:
        lines.append("错误：" + message)
    for message in report["warnings"]:
        lines.append("提示：" + message)
    if "output" in report:
        verify = report["verification"]
        lines.extend(
            [
                f"输出：{report['output']}",
                f"成功插入：{report['inserted_count']} 处",
                f"非插图段落逐字节一致：{verify['non_target_paragraphs_byte_identical']} 段",
                f"其他原有部件内容一致：{verify['preserved_original_parts']} 个",
                "图片为嵌入式；图名紧随下一段；居中、无缩进；行距由本次配置决定（默认 1.5 倍）。",
                "请在 WPS / Word 中检查分页、图片可读性，并更新目录。",
            ]
        )
    return "\n".join(lines) + "\n"
