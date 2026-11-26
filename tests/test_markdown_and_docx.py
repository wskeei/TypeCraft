"""Unit tests for config normalization, Markdown parsing, and DOCX generation."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import (
    ToolError,
    build_docx_bytes,
    normalize_markdown_config,
    parse_markdown,
    split_markdown_row,
    visual_length,
)

W_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


class TestMarkdownAndDocx(unittest.TestCase):
    def test_parse_markdown_and_inline_cleaning(self):
        source = (
            "# **项目标题**\n\n"
            "正文有 **加粗**、[链接](https://example.com) 和 `代码`。\n"
            "- [x] 已完成的任务\n"
            "**【此处插入图 1.1 系统总体架构图】**\n\n"
            "| 名称 | 说明 | 备注 |\n"
            "|:---|:---:|---:|\n"
            "| 基础配置表 | 系统默认参数说明 | A\\|B |\n"
            "| 代码 | `a|b` | ~~旧内容~~ |\n\n"
            "```javascript\n"
            "const answer = 42;\n"
            "console.log(answer);\n"
            "```\n"
        )
        blocks = parse_markdown(source)
        self.assertEqual([b["type"] for b in blocks], ["heading", "body", "body", "body", "table", "code", "code"])
        self.assertEqual(blocks[0]["level"], 1)
        self.assertEqual(blocks[0]["text"], "项目标题")
        self.assertEqual(blocks[1]["text"], "正文有 加粗、链接 和 代码。")
        self.assertEqual(blocks[2]["text"], "已完成的任务")
        self.assertEqual(blocks[3]["text"], "【此处插入图 1.1 系统总体架构图】")
        self.assertTrue(blocks[3].get("is_figure_marker"))
        self.assertEqual(blocks[4]["rows"][1][2], "A|B")
        self.assertEqual(blocks[4]["rows"][2][1], "a|b")
        self.assertEqual(blocks[4]["rows"][2][2], "旧内容")
        self.assertEqual(split_markdown_row("| A\\|B | `C|D` | E |"), ["A|B", "`C|D`", "E"])
        self.assertEqual(visual_length("中A"), 3)

    def test_config_defaults_margins_and_legacy_keys(self):
        cfg = normalize_markdown_config()
        self.assertEqual(cfg["page"]["paper"], "A4")
        self.assertEqual(cfg["page"]["margin_top_cm"], 2.54)
        self.assertEqual(cfg["page"]["margin_left_cm"], 3.18)

        custom = normalize_markdown_config(
            {
                "page": {"marginTopCm": 2.0, "marginLeftCm": 2.5, "marginRightCm": 2.5},
                "document": {"bodyFontSize": 12, "headingStyleMap": {"1": 1, "2": 2}},
                "table": {"headerBold": False, "minimumColumnWidthCm": 2.0},
            }
        )
        self.assertEqual(custom["page"]["margin_top_cm"], 2.0)
        self.assertEqual(custom["document"]["body_font_size"], 12.0)
        self.assertEqual(custom["document"]["heading_style_map"]["1"], 1)
        self.assertFalse(custom["table"]["header_bold"])

        with self.assertRaises(ToolError):
            normalize_markdown_config({"page": {"margin_left_cm": 9.5, "margin_right_cm": 9.5}})

    def test_build_docx_structure_margins_styles_and_table_widths(self):
        md = (
            "# 第一章 总体设计\n\n"
            "这是正文段落，包含中文与 English 混排。\n\n"
            "| 编号 | 详细说明内容较长的一列 | 备注 |\n"
            "|---|---|---|\n"
            "| 1 | 这里有很多说明文字用于拉开列宽权重 | OK |\n"
        )
        cfg = normalize_markdown_config(
            {
                "page": {
                    "paper": "A4",
                    "orientation": "portrait",
                    "margin_top_cm": 2.0,
                    "margin_bottom_cm": 2.0,
                    "margin_left_cm": 2.5,
                    "margin_right_cm": 2.5,
                },
                "fonts": {"chinese": "仿宋", "western": "Arial"},
                "document": {"heading_style_map": {"1": 2}, "body_font_size": 12},
            }
        )
        raw, stats = build_docx_bytes(md, cfg)
        self.assertEqual(stats["heading_count"], 1)
        self.assertEqual(stats["paragraph_count"], 1)
        self.assertEqual(stats["table_count"], 1)

        with ZipFile(BytesIO(raw)) as archive:
            self.assertIsNone(archive.testzip())
            names = set(archive.namelist())
            for required in (
                "[Content_Types].xml",
                "_rels/.rels",
                "word/_rels/document.xml.rels",
                "word/styles.xml",
                "word/settings.xml",
                "word/document.xml",
            ):
                self.assertIn(required, names)
            doc_root = ET.fromstring(archive.read("word/document.xml"))

        # Check page margins in sectPr
        pg_mar = doc_root.find(".//w:sectPr/w:pgMar", W_NS)
        self.assertIsNotNone(pg_mar)
        expected_2cm = round(2.0 * 1440 / 2.54)
        expected_2_5cm = round(2.5 * 1440 / 2.54)
        self.assertEqual(int(pg_mar.get(f"{{{W_NS['w']}}}top")), expected_2cm)
        self.assertEqual(int(pg_mar.get(f"{{{W_NS['w']}}}left")), expected_2_5cm)

        # Check mapped heading style Heading2 and fonts
        first_p = doc_root.find("w:body/w:p[1]", W_NS)
        pstyle = first_p.find("w:pPr/w:pStyle", W_NS)
        self.assertEqual(pstyle.get(f"{{{W_NS['w']}}}val"), "Heading2")
        rfonts = first_p.find("w:r/w:rPr/w:rFonts", W_NS)
        self.assertEqual(rfonts.get(f"{{{W_NS['w']}}}eastAsia"), "仿宋")
        self.assertEqual(rfonts.get(f"{{{W_NS['w']}}}ascii"), "Arial")

        # Check table grid columns: middle column is widest and sum equals usable width
        grid_cols = [
            int(col.get(f"{{{W_NS['w']}}}w"))
            for col in doc_root.findall(".//w:tbl/w:tblGrid/w:gridCol", W_NS)
        ]
        self.assertEqual(len(grid_cols), 3)
        self.assertGreater(grid_cols[1], grid_cols[0])
        self.assertGreater(grid_cols[1], grid_cols[2])
        expected_usable = round((21.0 - 5.0) * 1440 / 2.54)
        self.assertEqual(sum(grid_cols), expected_usable)


if __name__ == "__main__":
    unittest.main()
