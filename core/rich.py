"""Word-native formatting and per-document relationships."""
from copy import deepcopy
import re
import xml.etree.ElementTree as ET

from .word_xml import CT_NS, PR_NS, R_NS, W_NS, XML_NS, _q, _w, _sanitize_text
from .figure_inserter import image_drawing, png_dimensions

MATH = "http://schemas.openxmlformats.org/officeDocument/2006/math"
TOKEN = re.compile(
    r"(!?)\[([^\[\]]*)\]\(([^)]+)\)|(\*\*|__|~~|`|\*(?=\S)|(?<!\w)_(?=\S)|\${1,2})(.+?)(?<!\s)\4"
)
TITLE = re.compile(r"^[^，。！？；：:]{2,42}(?:通知|纪要|报告|总结|计划|方案|办法|公告|申请书|说明|意见)$")
LEVELS = [r"[一二三四五六七八九十百]+、", r"（[一二三四五六七八九十百]+）", r"\d+[、．]"]


def structure(blocks):
    for i, block in enumerate(blocks):
        if block["type"] not in ("body", "paragraph") or block.get("list") or block.get("quote"):
            continue
        text = block["text"].strip()
        if i == 0 and TITLE.fullmatch(text):
            block.update(type="heading", level=1, align="center")
        elif len(text) <= 45 and not re.search("[，。！？；]", text):
            for level, pattern in enumerate(LEVELS, 1):
                if re.match(pattern + ".+", text):
                    block.update(type="heading", level=level)
                    break
            else:
                if i >= len(blocks)-2 and re.fullmatch(r"\d{4}年\d{1,2}月\d{1,2}日|.{2,24}(?:办公室|委员会|有限公司|项目组)", text):
                    block["align"] = "right"


class RichDocument:
    def __init__(self, rels, types, image_root, width):
        self.rels = ET.fromstring(rels)
        self.types = ET.fromstring(types)
        self.root = image_root.resolve() if image_root else None
        self.width = width
        self.media = {}
        self.numbers = _w("numbering")
        self.active = {}
        self.count = 0

    def relate(self, kind, target, **attrs):
        key = f"rId{len(self.rels)+1}"
        ET.SubElement(self.rels, _q(PR_NS, "Relationship"), Id=key, Type=f"{R_NS}/{kind}",
                      Target=target, **attrs)
        return key

    def image(self, run, target, alt):
        if not self.root or not target.lower().endswith(".png"):
            return False
        if ":" in target or target.startswith(("/", "\\")):
            return False
        path = (self.root / target).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            return False
        data = path.read_bytes()
        w, h = png_dimensions(data)
        scale = min(2.54/96, self.width/w, 20/h)
        index = len(self.media)+1
        key = f"media/quick{index}.png"
        self.media[key] = data
        rid = self.relate("image", key)
        run.remove(run[1])
        run.append(image_drawing(w*scale, h*scale, index, rid, path.name, "", alt))
        return True

    def inline(self, paragraph, raw):
        base = paragraph.find(_q(W_NS, "r"))
        if base is None:
            return
        paragraph.remove(base)

        def emit(text, parent=paragraph):
            run = deepcopy(base)
            run[1].text = _sanitize_text(text)
            run[1].set(_q(XML_NS, "space"), "preserve")
            parent.append(run)
            return run

        pos = 0
        for match in TOKEN.finditer(raw):
            if match.start() > pos:
                emit(raw[pos:match.start()])
            pos = match.end()
            image, label, url, mark, content = match.groups()
            if image:
                self.image(emit(label or url), url, label)
            elif url and url.startswith(("https://", "http://", "mailto:")):
                link = _w("hyperlink")
                link.set(_q(R_NS, "id"), self.relate("hyperlink", url, TargetMode="External"))
                paragraph.append(link)
                emit(label, link)[0].insert(3, _w("color", val="12664E"))
            elif url:
                emit(match[0])
            elif mark.startswith("$"):
                math = ET.SubElement(paragraph, _q(MATH, "oMath"))
                run = ET.SubElement(math, _q(MATH, "r"))
                ET.SubElement(run, _q(MATH, "t")).text = content
            else:
                props = emit(content)[0]
                if mark in ("**", "__"):
                    props[1].attrib.clear()
                    props[2].attrib.clear()
                elif mark == "`":
                    props[0].set(_q(W_NS, "ascii"), "Consolas")
                else:
                    props.insert(3, _w("strike" if mark == "~~" else "i"))
        if pos < len(raw):
            emit(raw[pos:])

    def number(self, ppr, depth, marker):
        ordered = marker[0].isdigit()
        self.active = {k:v for k,v in self.active.items() if k <= depth}
        if depth not in self.active or self.active[depth][0] != ordered:
            self.count += 1
            n = self.count
            self.active[depth] = ordered, n
            abstract = _w("abstractNum", abstractNumId=n)
            level = _w("lvl", ilvl=depth)
            level.extend([_w("start", val=int(marker[:-1]) if ordered else 1),
                          _w("numFmt", val="decimal" if ordered else "bullet"),
                          _w("lvlText", val=f"%{depth+1}"+marker[-1] if ordered else "•")])
            abstract.append(_w("multiLevelType", val="multilevel"))
            abstract.append(level)
            self.numbers.insert(n-1, abstract)
            num = _w("num", numId=n)
            num.append(_w("abstractNumId", val=n))
            self.numbers.append(num)
        props = _w("numPr")
        props.extend([_w("ilvl", val=depth), _w("numId", val=self.active[depth][1])])
        ppr.insert(1, props)
        ppr.remove(ppr.find(_q(W_NS, "ind")))
        ppr.append(_w("ind", left=420*(depth+1), hanging=360))

    def format(self, node, block):
        if "list" not in block:
            self.active.clear()
        if block["type"] == "table":
            for row, cells in zip(node.findall(_q(W_NS, "tr")), block["raw_rows"]):
                for p, raw in zip(row.iter(_q(W_NS, "p")), cells):
                    self.inline(p, raw)
            return
        props = node[0]
        if "list" in block:
            self.number(props, *block["list"])
        if block.get("quote"):
            props[-1] = _w("ind", left=720)
            props.insert(1, _w("pBdr"))
            props[1].append(_w("left", val="single", sz=12, space=8, color="92AAAB"))
        if "align" in block:
            props.append(_w("jc", val=block["align"]))
        if block.get("inline") in ("<!-- pagebreak -->", r"\pagebreak"):
            node[1][1] = _w("br", type="page")
        elif "inline" in block:
            self.inline(node, block["inline"])

    def write(self, archive):
        if self.count:
            self.relate("numbering", "numbering.xml")
            ET.SubElement(self.types, _q(CT_NS, "Override"), PartName="/word/numbering.xml",
                          ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml")
            archive.writestr("word/numbering.xml", ET.tostring(self.numbers, encoding="utf-8"))
        if self.media:
            self.types.insert(0, ET.Element(_q(CT_NS, "Default"), Extension="png", ContentType="image/png"))
            for key, data in self.media.items():
                archive.writestr("word/"+key, data)
        archive.writestr("[Content_Types].xml", ET.tostring(self.types, encoding="utf-8"))
        archive.writestr("word/_rels/document.xml.rels", ET.tostring(self.rels, encoding="utf-8"))
