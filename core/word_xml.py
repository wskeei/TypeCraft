"""Shared WordprocessingML namespaces and element helpers."""
import re
from typing import Any
import xml.etree.ElementTree as ET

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
