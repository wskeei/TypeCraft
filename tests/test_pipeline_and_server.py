"""End-to-end tests for Markdown->DOCX->Figure Insertion pipeline, HTTP server, and CLI."""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile
import zlib

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import FigureSettings, build_docx_file, insert, make_plan, normalize_markdown_config
from server import WorkbenchServer


def make_png(width: int = 800, height: int = 400) -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    raw_rows = b"".join(b"\x00" + b"\x24\x74\x5a" * width for _ in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw_rows, 1))
        + chunk(b"IEND", b"")
    )


def multipart_body(fields: list[tuple[str, bytes, str | None]]) -> tuple[bytes, str]:
    boundary = "----TypeCraftTestBoundary987654"
    chunks: list[bytes] = []
    for name, data, filename in fields:
        chunks.append(f"--{boundary}\r\n".encode())
        if filename is not None:
            chunks.append(
                f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                f"Content-Type: application/octet-stream\r\n\r\n".encode("utf-8")
            )
        else:
            chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        chunks.append(data)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


class TestPipelineAndServer(unittest.TestCase):
    def test_end_to_end_pipeline_respects_custom_margins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "images"
            images.mkdir()
            png_bytes = make_png(1200, 600)
            (images / "图1.1_系统架构图.png").write_bytes(png_bytes)

            md = (
                "# 第一章 系统总体架构\n\n"
                "系统采用分层架构设计。\n\n"
                "**【此处插入图 1.1 系统架构图】**\n\n"
                "| 模块 | 说明 |\n"
                "|---|---|\n"
                "| 核心引擎 | 负责排版与插图 |\n"
            )

            # Narrow margins vs wide margins -> narrow should allow a wider embedded figure
            narrow_docx = root / "narrow.docx"
            wide_docx = root / "wide.docx"
            build_docx_file(
                md,
                narrow_docx,
                normalize_markdown_config(
                    {"page": {"margin_left_cm": 1.27, "margin_right_cm": 1.27}}
                ),
            )
            build_docx_file(
                md,
                wide_docx,
                normalize_markdown_config(
                    {"page": {"margin_left_cm": 5.08, "margin_right_cm": 5.08}}
                ),
            )

            narrow_plan = make_plan(narrow_docx, images, FigureSettings())
            wide_plan = make_plan(wide_docx, images, FigureSettings())
            self.assertEqual(narrow_plan.errors, [])
            self.assertEqual(wide_plan.errors, [])
            self.assertGreater(narrow_plan.figures[0].width_cm, wide_plan.figures[0].width_cm + 5.0)

            out_docx = root / "final.docx"
            report = insert(narrow_plan, out_docx)
            self.assertEqual(report["inserted_count"], 1)
            self.assertEqual(report["verification"]["remaining_markers"], 0)
            self.assertEqual(report["verification"]["inline_picture_count"], 1)
            with ZipFile(out_docx) as zf:
                self.assertIsNone(zf.testzip())
                media_files = [n for n in zf.namelist() if n.startswith("word/media/")]
                self.assertEqual(len(media_files), 1)
                self.assertEqual(zf.read(media_files[0]), png_bytes)

    def test_http_server_two_step_handoff_and_security(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = WorkbenchServer(tmp)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                base = server.url
                origin = server.origin

                # 1. Health & UI assets
                with urlopen(base + "api/health") as resp:
                    health = json.load(resp)
                    self.assertTrue(health["ok"])
                    self.assertEqual(health["application"], "typecraft")
                with urlopen(base + "index.html") as resp:
                    html = resp.read().decode("utf-8")
                    self.assertIn("Markdown 转 Word", html)

                # 2. Origin security check
                bad_req = Request(
                    base + "api/markdown/config",
                    data=b"{}",
                    headers={"Content-Type": "application/json", "Origin": "http://evil.example"},
                    method="POST",
                )
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(bad_req)
                self.assertEqual(ctx.exception.code, 400)

                # 3. Step 1: Convert multi-file Markdown -> DOCX
                md_payload = json.dumps(
                    {
                        "documents": [
                            {"name": "01_概述.md", "content": "# 概述\n\n第一段内容。\n"},
                            {"name": "02_架构.md", "content": "## 架构\n\n【此处插入图 2.1 部署图】\n"},
                        ],
                        "output_name": "合并标书.docx",
                        "config": {"page": {"margin_left_cm": 2.5, "margin_right_cm": 2.5}},
                    }
                ).encode("utf-8")
                req1 = Request(
                    base + "api/markdown/convert",
                    data=md_payload,
                    headers={"Content-Type": "application/json", "Origin": origin},
                    method="POST",
                )
                with urlopen(req1) as resp:
                    step1 = json.load(resp)
                self.assertTrue(step1["ok"])
                self.assertEqual(step1["output_name"], "合并标书.docx")
                self.assertEqual(step1["stats"]["figure_marker_count"], 1)

                # Download Step 1 DOCX
                with urlopen(base + f"api/markdown/result/{step1['job_id']}/docx") as resp:
                    step1_docx = resp.read()
                with ZipFile(BytesIO(step1_docx)) as zf:
                    self.assertIsNone(zf.testzip())

                # 4. Step 2: Check figures using source_md_job_id handoff (no DOCX re-upload!)
                png_data = make_png(600, 300)
                body, ctype = multipart_body(
                    [
                        ("source_md_job_id", step1["job_id"].encode("utf-8"), None),
                        ("settings", json.dumps({"line_spacing": 1.5}).encode("utf-8"), None),
                        ("manifest", json.dumps(["图2.1_部署图.png"]).encode("utf-8"), None),
                        ("image_0", png_data, "image_0.png"),
                    ]
                )
                req2 = Request(
                    base + "api/figures/check",
                    data=body,
                    headers={"Content-Type": ctype, "Origin": origin},
                    method="POST",
                )
                with urlopen(req2) as resp:
                    check_res = json.load(resp)
                self.assertTrue(check_res["ok"])
                self.assertEqual(check_res["report"]["matched_count"], 1)
                self.assertEqual(check_res["report"]["errors"], [])

                # 5. Generate illustrated DOCX and download both DOCX & ZIP bundle
                req3 = Request(
                    base + "api/figures/generate",
                    data=json.dumps({"job_id": check_res["report"]["job_id"]}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "Origin": origin},
                    method="POST",
                )
                with urlopen(req3) as resp:
                    gen_res = json.load(resp)
                self.assertTrue(gen_res["ok"])
                self.assertEqual(gen_res["report"]["inserted_count"], 1)
                self.assertEqual(gen_res["report"]["output_name"], "合并标书_已插图.docx")

                fig_job_id = gen_res["report"]["job_id"]
                with urlopen(base + f"api/figures/result/{fig_job_id}/docx") as resp:
                    final_docx = resp.read()
                with ZipFile(BytesIO(final_docx)) as zf:
                    self.assertIsNone(zf.testzip())

                with urlopen(base + f"api/figures/result/{fig_job_id}/zip") as resp:
                    zip_data = resp.read()
                with ZipFile(BytesIO(zip_data)) as zf:
                    self.assertEqual(len(zf.namelist()), 3)
            finally:
                server.shutdown()
                server.server_close()

    def test_cli_pipeline_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_path = root / "ch1.md"
            md_path.write_text("# 标题\n\n正文。\n\n【此处插入图 1.1 示例图】\n", encoding="utf-8")
            img_dir = root / "imgs"
            img_dir.mkdir()
            (img_dir / "图1.1_示例图.png").write_bytes(make_png(400, 200))
            out_path = root / "done.docx"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "cli.py"),
                    "pipeline",
                    str(md_path),
                    "--images",
                    str(img_dir),
                    "-o",
                    str(out_path),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(out_path.is_file())
            self.assertTrue(out_path.with_suffix(".插图报告.txt").is_file())


if __name__ == "__main__":
    unittest.main()
