"""Shared single-document conversion, with no project discovery or external services."""
from io import BytesIO
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .config import ToolError
from .docx_builder import build_docx_bytes
from .presets import BUILTIN_PRESETS, load_preset, presets_dir
from .rich import TITLE

MARKUP = re.compile(
    r"(?m)^[ \t]*(?:#{1,6}\s|[-*+>]\s|\d+[.)]\s|~~~|```|<!-- pagebreak -->)"
    r"|\*\*.+?\*\*|~~.+?~~|`[^`]+`|!?\[[^\[\]\n]*\]\([^)]+\)|\| *:?-{3,}|(?<!\w)([*_])(?=\S).+?(?<!\s)\1(?!\w)|\$(?!\d+\s)[^$\n]+\$"
)


def default_preset():
    path = presets_dir() / ".quick-default"
    if path.exists():
        name = path.read_text(encoding="utf8").strip()
        if name in BUILTIN_PRESETS or (path.parent / f"{name}.json").is_file():
            return name
    return "standard"


def save_default(name):
    load_preset(name)
    path = presets_dir() / ".quick-default"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(name, encoding="utf8")


def safe_stem(name):
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:72].rstrip(" .")
    while len(clean.encode("utf8")) > 220:
        clean = clean[:-1]
    if re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", clean):
        clean = "_" + clean
    return clean or "output"


def convert(text, name="", mode="auto", preset=None, image_root=None):
    text = text.removeprefix("\ufeff")
    if not text.strip():
        raise ToolError("请输入非空文本。")
    if mode not in ("auto", "plain", "markdown"):
        raise ToolError("未知输入格式")
    first = text.strip().splitlines()[0].strip()
    title = re.match(r"^#{1,6}\s+(.+)", first)
    stem = Path(name).stem if name else ""
    if mode != "plain" and title:
        stem = title[1].strip("*# ")
    elif mode == "auto" and TITLE.fullmatch(first):
        stem = first
    fmt = mode
    if mode == "auto":
        fmt = "markdown" if name.lower().endswith((".md", ".markdown")) or MARKUP.search(text) else "text"
    cfg, _ = load_preset(preset or default_preset())
    data, stats = build_docx_bytes(text, cfg, plain=fmt != "markdown",
                                   smart=mode == "auto", image_root=image_root)
    try:
        with ZipFile(BytesIO(data)) as package:
            for part in package.namelist():
                if part.endswith((".xml", ".rels")):
                    ET.fromstring(package.read(part))
    except ET.ParseError as exc:
        raise ToolError("文档 XML 校验失败，请检查输入中的特殊字符。") from exc
    return safe_stem(stem), data, fmt, stats


def write_unique(target, data, force=False):
    target = target.expanduser().absolute()
    if target.suffix.lower() != ".docx":
        raise ToolError("输出文件必须以 .docx 结尾。")
    target.parent.mkdir(parents=True, exist_ok=True)
    for index in range(1, 10001):
        path = target if index == 1 else target.with_name(f"{target.stem} ({index}).docx")
        try:
            with path.open("wb" if force else "xb") as stream:
                stream.write(data)
            return str(path)
        except FileExistsError:
            continue
    raise ToolError("同名文件过多，请更换输出名称。")


def download(values):
    """Browser inputs are in-memory only and cannot resolve server-side paths."""
    from zipfile import ZIP_STORED

    items = values.get("files")
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise ToolError("请选择 1 至 100 份文档。")
    output = BytesIO()
    names = set()
    with ZipFile(output, "w", ZIP_STORED) as bundle:
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                raise ToolError("无效的文件内容")
            stem, data, _, _ = convert(item["text"], str(item.get("name", "")),
                                       values.get("mode", "auto"), values.get("preset"))
            filename = stem + ".docx"
            if len(items) == 1:
                return filename, data
            index = 1
            while filename.casefold() in names:
                index += 1
                filename = f"{stem} ({index}).docx"
            names.add(filename.casefold())
            bundle.writestr(filename, data)
    return "TypeCraft.zip", output.getvalue()
