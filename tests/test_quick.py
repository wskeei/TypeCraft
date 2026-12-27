from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from core.quick import convert, download
from core.docx_builder import W_NS
from test_cli_and_presets import run_cli, make_png


class QuickTests(unittest.TestCase):
    def test_batch_defaults_and_compact_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def cli(*args):
                result = run_cli(["quick", "--json", *args], cwd=root, presets_home=root)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return json.loads(result.stdout)

            cli("--set-default", "official")
            for name in ("a.txt", "b.md"):
                (root/name).write_text("# 年度/总结\n正文", encoding="utf8")
            result = cli("a.txt", "b.md", "--out-dir", "out")
            paths = [Path(file["output"]) for file in result["files"]]
            self.assertEqual([p.name for p in paths], ["年度_总结.docx", "年度_总结 (2).docx"])
            self.assertEqual(set(cli("a.txt")), {"ok", "output"})
            for path in paths:
                with ZipFile(path) as doc:
                    self.assertIn("仿宋", doc.read("word/document.xml").decode())

    def test_auto_literal_and_mixed(self):
        text = "订单 order_id_1，2 * 3 * 4，费用 $10 到 $20"
        _, data, fmt, _ = convert(text)
        self.assertEqual(fmt, "text")
        with ZipFile(BytesIO(data)) as doc:
            self.assertIn(text, doc.read("word/document.xml").decode())
        _, data, fmt, stats = convert("会议纪要\n一、议程\n**讨论**下一步")
        self.assertEqual((fmt, stats["heading_count"]), ("markdown", 2))

    def test_chinese(self):
        text = "关于项目管理的通知\n一、要求\n（一）实施\n1、人员\n正文。\n项目办公室\n2026年6月30日"
        name, data, fmt, stats = convert(text)
        self.assertEqual((name, fmt, stats["heading_count"]), ("关于项目管理的通知", "text", 4))
        with ZipFile(BytesIO(data)) as doc:
            xml = doc.read("word/document.xml").decode()
            self.assertEqual(xml.count('w:val="right"'), 2)
            self.assertIn('w:val="center"', xml)
        self.assertEqual(convert(text, mode="plain")[3]["heading_count"], 0)

    def test_rich(self):
        text = ("# 标题\n1. **加粗**\n  - *子项*\n2. ~~删除~~\n> [链接](https://example.org)\n"
                "$x+y$\n<!-- pagebreak -->\n|甲|乙|\n|---|---|\n|**粗**|细|\n![图](image.png)")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"image.png").write_bytes(make_png())
            data = convert(text, image_root=root)[1]
            with ZipFile(BytesIO(data)) as doc:
                xml = ET.fromstring(doc.read("word/document.xml"))
                for tag in ["i", "strike", "hyperlink", "br", "tbl", "drawing", "pBdr"]:
                    self.assertIsNotNone(xml.find(f".//{{{W_NS}}}{tag}"), tag)
                self.assertEqual(len(xml.findall(".//{*}numPr")), 3)
                self.assertIsNotNone(xml.find(".//{*}oMath"))
                self.assertIn("word/numbering.xml", doc.namelist())
                self.assertIn(b"https://example.org", doc.read("word/_rels/document.xml.rels"))
                self.assertEqual(doc.read("word/media/quick1.png"), make_png())
            _, web = download({"files": [{"text": text}]})
            with ZipFile(BytesIO(web)) as doc:
                self.assertNotIn("word/media/quick1.png", doc.namelist())

    def test_web_batch(self):
        name, data = download({"files": [{"text": "# 同名"}]*2})
        self.assertEqual(name, "TypeCraft.zip")
        with ZipFile(BytesIO(data)) as archive:
            self.assertEqual(archive.namelist(), ["同名.docx", "同名 (2).docx"])
