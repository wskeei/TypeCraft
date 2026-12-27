"""Comprehensive tests for CLI subcommands, JSON output, presets, inspector, and Web preset sync."""
from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from zipfile import ZipFile
import zlib

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import (
    FigureSettings,
    ToolError,
    build_docx_file,
    delete_preset,
    insert,
    inspect_markdown,
    list_presets,
    load_preset,
    make_plan,
    save_preset,
)
from server import WorkbenchServer


def make_png(width: int = 800, height: int = 400) -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    raw_rows = b"".join(b"\x00" + b"\x1a\x73\x56" * width for _ in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw_rows, 1))
        + chunk(b"IEND", b"")
    )


def run_cli(
    args: list[str],
    *,
    cwd: Path,
    presets_home: Path,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["TYPECRAFT_PRESETS_DIR"] = str(presets_home)
    return subprocess.run(
        [sys.executable, str(ROOT / "cli.py"), *args],
        cwd=str(cwd),
        env=env,
        input=stdin_text,
        capture_output=True,
        text=True,
    )


class TestCliAndPresets(unittest.TestCase):
    def test_quick_plain_stdin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "typecraft.json").write_text("invalid", encoding="utf-8")
            body = "测试文字" * 1500
            args = ["quick", "--plain", "--json", "--verbose"]
            result = run_cli(args, cwd=root, presets_home=root, stdin_text="# **原文**\n" + body)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            data = json.loads(result.stdout)
            self.assertEqual(data["stats"]["paragraph_count"], 2)
            with ZipFile(data["output"]) as doc:
                xml = doc.read("word/document.xml").decode()
                self.assertIn("# **原文**", xml)
                self.assertIn(body, xml)
            retry = run_cli(args, cwd=root, presets_home=root, stdin_text="不能覆盖")
            self.assertEqual(retry.returncode, 0)
            self.assertEqual(Path(json.loads(retry.stdout)["output"]).name, "output (2).docx")
            with ZipFile(data["output"]) as doc:
                self.assertIn(body, doc.read("word/document.xml").decode())

    def test_quick_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, flags, headings in [
                ("a.md", [], 1), ("b.txt", ["--plain"], 0), ("b.txt", ["--markdown", "--force"], 1)
            ]:
                (root / name).write_text("# 标题", encoding="utf-8")
                result = run_cli(["quick", name, "--json", "--verbose", *flags], cwd=root, presets_home=root)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(json.loads(result.stdout)["stats"]["heading_count"], headings)
                self.assertTrue(Path(json.loads(result.stdout)["output"]).is_file())
            empty = run_cli(["quick", "--plain"], cwd=root, presets_home=root, stdin_text="  ")
            self.assertEqual(empty.returncode, 2)
            self.assertFalse((root / "output.docx").exists())

    def test_insert_overwrite_and_report_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "images"
            images.mkdir()
            (images / "图1.1_架构图.png").write_bytes(make_png(600, 300))

            src_docx = root / "src.docx"
            build_docx_file("# 标题\n\n【此处插入图 1.1 架构图】\n", src_docx)
            out_docx = root / "final.docx"

            plan = make_plan(src_docx, images, FigureSettings())
            rep1 = insert(plan, out_docx, write_report=False)
            self.assertTrue(out_docx.is_file())
            self.assertNotIn("report_json", rep1)
            self.assertFalse(out_docx.with_suffix(".插图报告.json").exists())

            # Without overwrite -> fails
            with self.assertRaises(ToolError):
                insert(plan, out_docx, overwrite=False)

            # With overwrite + custom report_dir -> succeeds
            report_dir = root / "reports"
            rep2 = insert(plan, out_docx, overwrite=True, write_report=True, report_dir=report_dir)
            self.assertTrue(Path(rep2["report_json"]).is_file())
            self.assertEqual(Path(rep2["report_json"]).parent, report_dir.resolve())

    def test_inspector_detects_misplaced_and_mismatched_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "imgs"
            images.mkdir()
            (images / "图1.1_正确图名.png").write_bytes(make_png(500, 300))
            (images / "图1.2_错误文件名.png").write_bytes(make_png(500, 300))
            (images / "图9.9_多余图.png").write_bytes(make_png(500, 300))

            bad_md = (
                "# 第一章 【此处插入图 1.8 标题内标记】\n\n"
                "【此处插入图 1.1 正确图名】\n\n"
                "【此处插入图 1.2 正文图名】\n\n"
                "【此处插入图 1.3 缺失图片】\n\n"
                "正文混排 【此处插入图 1.4 混排图】\n\n"
                "| 列1 | 列2 |\n"
                "|---|---|\n"
                "| a | 【此处插入图 1.5 表格内标记】 |\n\n"
                "```\n"
                "【此处插入图 1.6 代码块内标记】\n"
                "```\n"
            )
            report = inspect_markdown([("ch1.md", bad_md)], image_dir=images)
            self.assertFalse(report["ok"])
            self.assertEqual(report["matched_count"], 1)
            self.assertEqual(len(report["missing_figures"]), 1)
            self.assertEqual(report["missing_figures"][0]["expected_filename"], "图1.3_缺失图片.png")
            self.assertEqual(report["unused_images"], ["图1.2_错误文件名.png", "图9.9_多余图.png"])
            joined_errors = "\n".join(report["errors"])
            self.assertIn("标题行", joined_errors)
            self.assertIn("表格中", joined_errors)
            self.assertIn("代码块", joined_errors)
            self.assertIn("不一致", joined_errors)
            self.assertIn("没有找到图片", joined_errors)

    def test_cli_init_inspect_pipeline_zero_arg_and_force_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            presets_home = root / "_presets"
            project = root / "bid_project"
            project.mkdir()

            # 1. Initialize project with --scaffold --json
            init_res = run_cli(["init", ".", "--preset", "bid-h1", "--scaffold", "--json"], cwd=project, presets_home=presets_home)
            self.assertEqual(init_res.returncode, 0, msg=init_res.stderr)
            init_data = json.loads(init_res.stdout)
            self.assertTrue(init_data["ok"])
            self.assertTrue((project / "typecraft.json").is_file())
            self.assertTrue((project / "图片_PNG").is_dir())
            self.assertTrue((project / "交付输出").is_dir())

            # Create chapter directories (testing natural sort: 第2章 before 第10章, excluding drawing spec)
            ch2 = project / "第2章_实施方案"
            ch10 = project / "第10章_运维保障"
            ch2.mkdir()
            ch10.mkdir()
            (ch2 / "第2章_实施方案.md").write_text(
                "# 第二章 实施方案\n\n实施步骤如下。\n\n【此处插入图 2.1 实施流程图】\n",
                encoding="utf-8",
            )
            (ch2 / "第2章_图片绘制说明.md").write_text(
                "# 图片绘制说明（不应被合入正文）\n\n【此处插入图 9.9 假标记】\n",
                encoding="utf-8",
            )
            (ch10 / "第10章_运维保障.md").write_text(
                "# 第十章 运维保障\n\n运维说明。\n",
                encoding="utf-8",
            )

            # 2. Inspect before PNG exists -> fails with ok:false and missing_figures
            ins_fail = run_cli(["inspect", "--json"], cwd=project, presets_home=presets_home)
            self.assertEqual(ins_fail.returncode, 2)
            ins_fail_data = json.loads(ins_fail.stdout)
            self.assertFalse(ins_fail_data["ok"])
            self.assertEqual(len(ins_fail_data["missing_figures"]), 1)
            self.assertEqual(ins_fail_data["missing_figures"][0]["expected_filename"], "图2.1_实施流程图.png")
            # Confirm drawing spec was excluded and natural sort put 第2章 before 第10章
            self.assertEqual(len(ins_fail_data["files"]), 2)
            self.assertIn("第2章_实施方案.md", ins_fail_data["files"][0])
            self.assertIn("第10章_运维保障.md", ins_fail_data["files"][1])

            # 3. Add PNG and re-inspect -> ok:true
            (project / "图片_PNG" / "图2.1_实施流程图.png").write_bytes(make_png(800, 400))
            ins_ok = run_cli(["inspect", "--json"], cwd=project, presets_home=presets_home)
            self.assertEqual(ins_ok.returncode, 0, msg=ins_ok.stdout + ins_ok.stderr)
            self.assertTrue(json.loads(ins_ok.stdout)["ok"])

            # 4. Zero-arg pipeline --check --json -> ok:true
            chk = run_cli(["pipeline", "--check", "--json"], cwd=project, presets_home=presets_home)
            self.assertEqual(chk.returncode, 0, msg=chk.stdout + chk.stderr)
            chk_data = json.loads(chk.stdout)
            self.assertTrue(chk_data["ok"])
            self.assertEqual(chk_data["figure_report"]["matched_count"], 1)

            # 5. Zero-arg pipeline build -> creates final docx; second build fails without --force, succeeds with --force --no-report
            run1 = run_cli(["pipeline", "--json"], cwd=project, presets_home=presets_home)
            self.assertEqual(run1.returncode, 0, msg=run1.stdout + run1.stderr)
            run1_data = json.loads(run1.stdout)
            self.assertTrue(run1_data["ok"])
            out_docx = Path(run1_data["output"])
            self.assertTrue(out_docx.is_file())

            run2_fail = run_cli(["pipeline", "--json"], cwd=project, presets_home=presets_home)
            self.assertEqual(run2_fail.returncode, 2)
            self.assertFalse(json.loads(run2_fail.stdout)["ok"])

            inter_docx = project / "交付输出" / "中间稿.docx"
            run3_ok = run_cli(
                ["pipeline", "--force", "--no-report", "--keep-intermediate", str(inter_docx), "--json"],
                cwd=project,
                presets_home=presets_home,
            )
            self.assertEqual(run3_ok.returncode, 0, msg=run3_ok.stdout + run3_ok.stderr)
            run3_data = json.loads(run3_ok.stdout)
            self.assertTrue(run3_data["ok"])
            self.assertTrue(inter_docx.is_file())
            self.assertNotIn("report_json", run3_data["figure_report"])

    def test_cli_pipeline_gracefully_handles_text_only_and_stdin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            presets_home = root / "_presets"
            md = root / "note.md"
            md.write_text("# 纯文字文档\n\n没有插图标记的正文。\n", encoding="utf-8")
            img_dir = root / "empty_imgs"
            img_dir.mkdir()
            out_docx = root / "text_only.docx"

            # Without --strict-figures, pipeline outputs formatted DOCX cleanly
            res = run_cli(
                ["pipeline", str(md), "--images", str(img_dir), "-o", str(out_docx), "--json"],
                cwd=root,
                presets_home=presets_home,
            )
            self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
            data = json.loads(res.stdout)
            self.assertTrue(data["ok"])
            self.assertTrue(data["stage2_skipped"])
            self.assertEqual(data["stage2_skip_reason"], "no_figure_markers")
            self.assertTrue(out_docx.is_file())

            # With --strict-figures, it fails
            strict_res = run_cli(
                ["pipeline", str(md), "--images", str(img_dir), "-o", str(out_docx), "--strict-figures", "--force", "--json"],
                cwd=root,
                presets_home=presets_home,
            )
            self.assertEqual(strict_res.returncode, 2)
            self.assertFalse(json.loads(strict_res.stdout)["ok"])

            # Stdin support in md command
            stdin_out = root / "from_stdin.docx"
            stdin_res = run_cli(
                ["md", "-", "-o", str(stdin_out), "--preset", "bid-h1", "--json"],
                cwd=root,
                presets_home=presets_home,
                stdin_text="# 标准输入标题\n\n标准输入正文。\n",
            )
            self.assertEqual(stdin_res.returncode, 0, msg=stdin_res.stdout + stdin_res.stderr)
            self.assertTrue(stdin_out.is_file())
            with ZipFile(stdin_out) as zf:
                self.assertIsNone(zf.testzip())

    def test_preset_cli_and_server_shared_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            presets_home = root / "shared_presets"
            prev_env = os.environ.get("TYPECRAFT_PRESETS_DIR")
            os.environ["TYPECRAFT_PRESETS_DIR"] = str(presets_home)
            try:
                # Save via CLI
                cfg_file = root / "custom.json"
                cfg_file.write_text(
                    json.dumps({"fonts": {"chinese": "仿宋", "western": "Arial"}, "document": {"body_font_size": 12}}),
                    encoding="utf-8",
                )
                save_res = run_cli(
                    ["preset", "save", "项目专用", "--from", str(cfg_file), "--description", "测试方案", "--json"],
                    cwd=root,
                    presets_home=presets_home,
                )
                self.assertEqual(save_res.returncode, 0, msg=save_res.stdout + save_res.stderr)

                # Verify Web HTTP Server sees the CLI-saved preset and can save/delete presets too
                server = WorkbenchServer(tmp)
                thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
                thread.start()
                try:
                    with urlopen(server.url + "api/presets") as resp:
                        listing = json.load(resp)
                    self.assertTrue(listing["ok"])
                    names = {item["name"] for item in listing["presets"]}
                    self.assertIn("项目专用", names)
                    self.assertIn("bid-h1", names)

                    # Save a preset from Web API -> CLI must immediately load it
                    web_save = Request(
                        server.url + "api/presets/save",
                        data=json.dumps(
                            {
                                "name": "网页端方案",
                                "config": {"page": {"margin_left_cm": 2.0, "margin_right_cm": 2.0}},
                            }
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json", "Origin": server.origin},
                        method="POST",
                    )
                    with urlopen(web_save) as resp:
                        self.assertTrue(json.load(resp)["ok"])

                    loaded_cfg, source = load_preset("网页端方案")
                    self.assertEqual(loaded_cfg["page"]["margin_left_cm"], 2.0)
                    self.assertEqual(source, "preset:user:网页端方案")

                    # Delete via Web API
                    web_del = Request(
                        server.url + "api/presets/delete",
                        data=json.dumps({"name": "网页端方案"}).encode("utf-8"),
                        headers={"Content-Type": "application/json", "Origin": server.origin},
                        method="POST",
                    )
                    with urlopen(web_del) as resp:
                        self.assertTrue(json.load(resp)["ok"])
                    with self.assertRaises(ToolError):
                        load_preset("网页端方案")
                finally:
                    server.shutdown()
                    server.server_close()

                # Clean up via CLI delete
                del_res = run_cli(["preset", "delete", "项目专用", "--json"], cwd=root, presets_home=presets_home)
                self.assertEqual(del_res.returncode, 0, msg=del_res.stdout + del_res.stderr)
                self.assertTrue(json.loads(del_res.stdout)["ok"])
            finally:
                if prev_env is None:
                    os.environ.pop("TYPECRAFT_PRESETS_DIR", None)
                else:
                    os.environ["TYPECRAFT_PRESETS_DIR"] = prev_env

    def test_manifest_and_hermetic_render_and_auto_render_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            presets_home = root / "_presets"
            project = root / "auto_bid"
            project.mkdir()

            # Initialize project (auto_render=True by default)
            init_res = run_cli(
                ["init", ".", "--preset", "bid-h1", "--scaffold", "--json"],
                cwd=project,
                presets_home=presets_home,
            )
            self.assertEqual(init_res.returncode, 0, msg=init_res.stderr)

            ch1 = project / "第1章_架构"
            ch1.mkdir()
            (ch1 / "第1章_架构.md").write_text(
                "# 第一章 系统架构\n\n系统总体架构如下图所示。\n\n【此处插入图 1.1 系统总体架构图】\n",
                encoding="utf-8",
            )

            # 1. Manifest before any source -> status: missing_source
            m1 = run_cli(["manifest", "--only-pending", "--json"], cwd=project, presets_home=presets_home)
            self.assertEqual(m1.returncode, 0, msg=m1.stdout + m1.stderr)
            m1_data = json.loads(m1.stdout)
            self.assertFalse(m1_data["all_ready"])
            self.assertEqual(m1_data["summary"]["missing_source"], 1)
            self.assertEqual(m1_data["tasks"][0]["status"], "missing_source")
            expected_drawio = Path(m1_data["tasks"][0]["expected_drawio"])

            # 2. Write a .drawio source -> manifest switches to needs_render
            expected_drawio.write_text(
                '<mxfile><diagram name="P1"><mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
                '<mxCell id="2" value="核心引擎" style="rounded=1;whiteSpace=wrap;html=1;" vertex="1" parent="1">'
                '<mxGeometry x="40" y="40" width="160" height="60" as="geometry"/></mxCell>'
                "</root></mxGraphModel></diagram></mxfile>",
                encoding="utf-8",
            )
            m2 = run_cli(["manifest", "--json"], cwd=project, presets_home=presets_home)
            self.assertEqual(m2.returncode, 0)
            m2_data = json.loads(m2.stdout)
            self.assertEqual(m2_data["summary"]["needs_render"], 1)
            self.assertEqual(m2_data["tasks"][0]["status"], "needs_render")

            # 3. Create a tiny executable mock draw.io binary that writes a valid PNG to -o <path>
            fake_bin = root / "fake_drawio.py"
            png_hex = make_png(900, 450).hex()
            fake_bin.write_text(
                f"#!{sys.executable}\n"
                "import sys\n"
                "from pathlib import Path\n"
                "args = sys.argv[1:]\n"
                "out = Path(args[args.index('-o') + 1])\n"
                f"out.write_bytes(bytes.fromhex('{png_hex}'))\n",
                encoding="utf-8",
            )
            fake_bin.chmod(0o755)

            # 4. Run render -> produces PNG, second run skips up-to-date
            r1 = run_cli(
                ["render", "--drawio-bin", str(fake_bin), "--json"],
                cwd=project,
                presets_home=presets_home,
            )
            self.assertEqual(r1.returncode, 0, msg=r1.stdout + r1.stderr)
            r1_data = json.loads(r1.stdout)
            self.assertTrue(r1_data["ok"])
            self.assertEqual(r1_data["rendered_count"], 1)
            self.assertEqual(r1_data["skipped_count"], 0)

            r2 = run_cli(
                ["render", "--drawio-bin", str(fake_bin), "--json"],
                cwd=project,
                presets_home=presets_home,
            )
            self.assertEqual(r2.returncode, 0)
            self.assertEqual(json.loads(r2.stdout)["skipped_count"], 1)

            # 5. Manifest now reports all_ready=True
            m3 = run_cli(["manifest", "--only-pending", "--json"], cwd=project, presets_home=presets_home)
            self.assertEqual(m3.returncode, 0)
            m3_data = json.loads(m3.stdout)
            self.assertTrue(m3_data["all_ready"])
            self.assertEqual(m3_data["tasks"], [])

            # 6. Delete PNG and run `pipeline --render --force --json` -> auto-renders & outputs final DOCX!
            rendered_png = project / "图片_PNG" / "图1.1_系统总体架构图.png"
            rendered_png.unlink()
            p_res = run_cli(
                ["pipeline", "--render", "--drawio-bin", str(fake_bin), "--force", "--json"],
                cwd=project,
                presets_home=presets_home,
            )
            self.assertEqual(p_res.returncode, 0, msg=p_res.stdout + p_res.stderr)
            p_data = json.loads(p_res.stdout)
            self.assertTrue(p_data["ok"])
            self.assertEqual(p_data["render_report"]["rendered_count"], 1)
            self.assertEqual(p_data["figure_report"]["inserted_count"], 1)
            self.assertTrue(Path(p_data["output"]).is_file())

    def test_table_figure_adjacency_blocking_and_spacer_protection(self):
        import xml.etree.ElementTree as ET
        from io import BytesIO
        from core import build_docx_bytes

        W_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        W_TBL = f"{{{W_NS['w']}}}tbl"
        W_P = f"{{{W_NS['w']}}}p"

        # 1. Inspector strictly rejects Table->Figure, Figure->Table, and cross-file Table->Figure
        md_table_then_fig = (
            "# 章节\n\n"
            "| 窗口 | 任务 |\n|---|---|\n| 第1周 | 启动 |\n\n"
            "【此处插入图 1.1 实施流程】\n\n"
            "| 阶段 | 交付 |\n|---|---|\n| 验收 | 报告 |\n"
        )
        rep = inspect_markdown([("ch1.md", md_table_then_fig)])
        self.assertFalse(rep["ok"])
        joined = "\n".join(rep["errors"])
        self.assertIn("与上方表格直接相连", joined)
        self.assertIn("与下方表格直接相连", joined)

        # Cross-file adjacency (ch1 ends with table, ch2 starts with figure marker)
        rep_cross = inspect_markdown(
            [
                ("ch1.md", "# 一\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"),
                ("ch2.md", "【此处插入图 2.1 架构图】\n"),
            ]
        )
        self.assertFalse(rep_cross["ok"])
        self.assertIn("与上方表格直接相连", "\n".join(rep_cross["errors"]))

        # Adding transitional text resolves both errors
        md_fixed = (
            "# 章节\n\n"
            "| 窗口 | 任务 |\n|---|---|\n| 第1周 | 启动 |\n\n"
            "结合上述安排，具体实施流程如下图所示：\n\n"
            "【此处插入图 1.1 实施流程】\n\n"
            "各阶段交付要求如下表所示：\n\n"
            "| 阶段 | 交付 |\n|---|---|\n| 验收 | 报告 |\n"
        )
        self.assertTrue(inspect_markdown([("ch1.md", md_fixed)])["ok"])

        # 2. docx_builder automatically inserts spacer paragraphs between adjacent table and figure marker
        docx_bytes, stats = build_docx_bytes(md_table_then_fig)
        self.assertEqual(stats["spacer_count"], 2)
        with ZipFile(BytesIO(docx_bytes)) as zf:
            doc_root = ET.fromstring(zf.read("word/document.xml"))
        body_children = [c for c in doc_root.find("w:body", W_NS) if c.tag in (W_P, W_TBL)]
        # Heading, Table1, Spacer, Marker, Spacer, Table2, TrailingSpacer
        self.assertEqual([c.tag for c in body_children], [W_P, W_TBL, W_P, W_P, W_P, W_TBL, W_P])

        # 3. figure_inserter handles external DOCX where <w:tbl> directly touches marker above AND below
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "imgs"
            images.mkdir()
            (images / "图1.1_实施流程.png").write_bytes(make_png(800, 400))

            # Construct an external DOCX with [Table1, MarkerP, Table2] directly adjacent
            ext_docx = root / "external.docx"
            with ZipFile(BytesIO(docx_bytes)) as zin, ZipFile(ext_docx, "w") as zout:
                for info in zin.infolist():
                    data = zin.read(info.filename)
                    if info.filename == "word/document.xml":
                        # Remove the two spacer paragraphs immediately around the marker to simulate external DOCX
                        parsed = ET.fromstring(data)
                        body = parsed.find("w:body", W_NS)
                        children = list(body)
                        # Remove children[2] (spacer before marker) and children[4] (spacer after marker)
                        body.remove(children[4])
                        body.remove(children[2])
                        data = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + ET.tostring(
                            parsed, encoding="utf-8"
                        )
                    zout.writestr(info, data)

            plan = make_plan(ext_docx, images, FigureSettings())
            self.assertEqual(plan.errors, [])
            self.assertTrue(plan.figures[0].spacer_before)
            self.assertTrue(plan.figures[0].spacer_after)
            self.assertTrue(any("已自动插入隔离空行防止遮挡" in w for w in plan.warnings))

            out_docx = root / "external_out.docx"
            insert_report = insert(plan, out_docx, write_report=False)
            self.assertEqual(insert_report["inserted_count"], 1)
            self.assertEqual(insert_report["verification"]["remaining_markers"], 0)
            with ZipFile(out_docx) as zf:
                out_root = ET.fromstring(zf.read("word/document.xml"))
            out_children = [c for c in out_root.find("w:body", W_NS) if c.tag in (W_P, W_TBL)]
            # Heading, Table1, SpacerBefore, ImageP, CaptionP, SpacerAfter, Table2, TrailingSpacer
            self.assertEqual([c.tag for c in out_children], [W_P, W_TBL, W_P, W_P, W_P, W_P, W_TBL, W_P])
            # Verify image paragraph has before=120 and after=60 breathing space
            img_spacing = out_children[3].find("w:pPr/w:spacing", W_NS)
            self.assertEqual(img_spacing.get(f"{{{W_NS['w']}}}before"), "120")
            self.assertEqual(img_spacing.get(f"{{{W_NS['w']}}}after"), "60")


if __name__ == "__main__":
    unittest.main()
