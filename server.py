"""Loopback-only local HTTP server for TypeCraft (Markdown-to-DOCX & batch figure insertion)."""
from __future__ import annotations

from dataclasses import asdict
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import threading
import time
from urllib.parse import quote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from core.quick import default_preset, download
from core import (
    ToolError,
    VERSION,
    build_docx_bytes,
    delete_preset,
    insert,
    list_presets,
    load_preset,
    make_plan,
    normalize_markdown_config,
    presets_dir,
    save_preset,
)
from core.config import validate_figure_settings_dict

ROOT = Path(__file__).resolve().parent
MAX_UPLOAD = 256 * 1024 * 1024
MAX_MARKDOWN_JSON = 32 * 1024 * 1024
_SAFE_FILENAME_STRIP = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def safe_relative(value: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or len(value) > 2048 or "\\" in value or "\x00" in value:
        raise ToolError("文件路径无效。")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in (".", "..") for part in value.split("/")):
        raise ToolError("文件路径不能指向文件夹之外。")
    return path


def safe_output_docx_name(name: str | None, fallback: str = "排版文档.docx") -> str:
    raw = _SAFE_FILENAME_STRIP.sub("_", str(name or "").strip()).strip(". ")
    if not raw:
        raw = fallback
    if not raw.lower().endswith(".docx"):
        raw = raw + ".docx"
    if len(raw) > 160:
        raw = raw[:155] + ".docx"
    return raw


class WorkbenchServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, directory: str | Path, session_file: Path | None = None, preferred_port: int = 0):
        try:
            super().__init__(("127.0.0.1", preferred_port), Handler)
        except OSError:
            if not preferred_port:
                raise
            super().__init__(("127.0.0.1", 0), Handler)
        self.token = secrets.token_urlsafe(32)
        self.prefix = "/s/" + self.token + "/"
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.directory = Path(directory).resolve()
        self.markdown_jobs: dict[str, dict] = {}
        self.figure_jobs: dict[str, dict] = {}
        self.jobs_lock = threading.Lock()
        self.session_file = session_file
        self.last_activity = time.monotonic()

    @property
    def url(self) -> str:
        return self.origin + self.prefix

    def format_figure_report(self, job: dict, report: dict) -> dict:
        result = dict(report)
        result["source_name"] = job["source"].name
        result["job_id"] = job["id"]
        folder_prefix = str(job["folder"]) + os.sep
        folder_posix = job["folder"].as_posix() + "/"
        for key in ("errors", "warnings"):
            result[key] = [
                text.replace(folder_prefix, "").replace(folder_posix, "")
                for text in report[key]
            ]
        result["figures"] = [
            dict(
                f,
                position=i,
                image_relative=Path(f["image"]).relative_to(job["images"]).as_posix(),
            )
            for i, f in enumerate(report["figures"])
        ]
        return result

    def prune(self) -> None:
        now = time.monotonic()
        with self.jobs_lock:
            for store in (self.markdown_jobs, self.figure_jobs):
                for key, job in list(store.items()):
                    if now - job["seen"] > 3600 and job["lock"].acquire(blocking=False):
                        try:
                            shutil.rmtree(job["folder"], ignore_errors=True)
                            del store[key]
                        finally:
                            job["lock"].release()


class Handler(BaseHTTPRequestHandler):
    server_version = "TypeCraftLocal"

    def log_message(self, *_):
        pass

    def route(self) -> str:
        parsed = urlsplit(self.path)
        if (
            self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
            or not parsed.path.startswith(self.server.prefix)
        ):
            raise ToolError("这个本地会话已失效，请重新双击启动器。")
        self.server.last_activity = time.monotonic()
        return parsed.path[len(self.server.prefix):]

    def send_bytes(self, data: bytes, content_type: str, status: int = 200, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' blob: data:; style-src 'self'; "
            "script-src 'self'; connect-src 'self'; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'",
        )
        if filename:
            ext = Path(filename).suffix or ".bin"
            self.send_header(
                "Content-Disposition",
                f'attachment; filename="download{ext}"; filename*=UTF-8\'\'{quote(filename)}',
            )
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def json_response(self, values: dict, status: int = 200) -> None:
        self.send_bytes(
            json.dumps(values, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
            status,
        )

    def do_GET(self) -> None:
        try:
            route = self.route()
            if route == "api/health":
                self.json_response(
                    {
                        "ok": True,
                        "application": "typecraft",
                        "version": VERSION,
                        "pid": os.getpid(),
                    }
                )
            elif route == "api/presets":
                items = []
                for item in list_presets():
                    try:
                        cfg, _ = load_preset(item["name"])
                    except ToolError:
                        continue
                    items.append({**item, "config": cfg})
                self.json_response(
                    {
                        "ok": True,
                        "presets_dir": str(presets_dir()),
                        "presets": items,
                        "quick_default": default_preset(),
                    }
                )
            elif route in ("", "index.html", "style.css", "app.js"):
                filename = route or "index.html"
                data = (ROOT / "web" / filename).read_bytes()
                ctype = mimetypes.guess_type(filename)[0] or "text/plain"
                self.send_bytes(data, ctype + "; charset=utf-8")
            elif route.startswith("api/markdown/result/"):
                parts = route.split("/")
                if len(parts) != 5 or parts[4] != "docx":
                    raise ToolError("下载地址无效。")
                with self.server.jobs_lock:
                    job = self.server.markdown_jobs.get(parts[3])
                if not job:
                    raise ToolError("任务已过期，请重新生成文档。")
                with job["lock"]:
                    job["seen"] = time.monotonic()
                    path = job["docx"]
                    self.send_bytes(path.read_bytes(), "application/octet-stream", filename=path.name)
            elif route.startswith("api/figures/result/"):
                parts = route.split("/")
                if len(parts) != 5 or parts[4] not in ("docx", "zip"):
                    raise ToolError("下载地址无效。")
                with self.server.jobs_lock:
                    job = self.server.figure_jobs.get(parts[3])
                if not job:
                    raise ToolError("任务已过期，请重新检查匹配。")
                with job["lock"]:
                    if not job.get("generated"):
                        raise ToolError("请先生成插图文档。")
                    job["seen"] = time.monotonic()
                    path = job[parts[4]]
                    self.send_bytes(path.read_bytes(), "application/octet-stream", filename=path.name)
            else:
                self.json_response({"ok": False, "error": "页面不存在。"}, 404)
        except (ToolError, OSError) as exc:
            self.json_response({"ok": False, "error": str(exc)}, 400)

    def read_body(self, limit: int = MAX_UPLOAD) -> bytes:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ToolError("请求长度无效。") from exc
        if not 0 < length <= limit:
            self.close_connection = True
            raise ToolError(f"本次提交的数据超过 {limit // 1024 // 1024} MB 上限，或请求为空。")
        self.connection.settimeout(120)
        body = self.rfile.read(length)
        if len(body) != length:
            raise ToolError("文件传输不完整，请重试。")
        return body

    def handle_markdown_convert(self, payload: dict) -> None:
        documents = payload.get("documents")
        if not isinstance(documents, list) or not documents:
            raise ToolError("请先粘贴 Markdown 内容或选择至少一个 .md 文件。")
        if len(documents) > 200:
            raise ToolError("单次最多合并 200 个 Markdown 文件。")

        sources: list[str] = []
        first_name = ""
        for item in documents:
            if not isinstance(item, dict) or not isinstance(item.get("content"), str):
                raise ToolError("Markdown 内容格式无效。")
            if not first_name and isinstance(item.get("name"), str) and item["name"].strip():
                first_name = Path(item["name"].strip()).stem
            sources.append(item["content"])

        config = normalize_markdown_config(payload.get("config"))
        docx_bytes, stats = build_docx_bytes(sources, config)

        requested_name = payload.get("output_name")
        if not requested_name or not str(requested_name).strip():
            requested_name = (first_name or "排版文档") + ".docx"
        output_name = safe_output_docx_name(requested_name)

        self.server.prune()
        with self.server.jobs_lock:
            if len(self.server.markdown_jobs) >= 48:
                raise ToolError("本次会话任务较多，请重启本地服务后继续。")

        job_id = secrets.token_urlsafe(18)
        folder = self.server.directory / ("md_" + job_id)
        folder.mkdir(parents=True)
        try:
            docx_path = folder / output_name
            docx_path.write_bytes(docx_bytes)
            job = {
                "id": job_id,
                "folder": folder,
                "docx": docx_path,
                "stats": stats,
                "lock": threading.Lock(),
                "seen": time.monotonic(),
            }
            with self.server.jobs_lock:
                self.server.markdown_jobs[job_id] = job
            self.json_response(
                {
                    "ok": True,
                    "job_id": job_id,
                    "output_name": output_name,
                    "size_bytes": len(docx_bytes),
                    "stats": stats,
                }
            )
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def handle_figure_check(self) -> None:
        content_type = self.headers.get("Content-Type", "")
        if not content_type.startswith("multipart/form-data;"):
            raise ToolError("请选择文档和 PNG 图片文件夹。")
        message = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: " + content_type.encode("ascii") + b"\r\nMIME-Version: 1.0\r\n\r\n" + self.read_body()
        )
        if not message.is_multipart():
            raise ToolError("文件传输格式无效。")
        parts = {}
        for part in message.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if not name or name in parts:
                raise ToolError("文件传输包含重复项目。")
            parts[name] = part

        has_upload_doc = "document" in parts
        has_md_job = "source_md_job_id" in parts
        if (not has_upload_doc and not has_md_job) or "manifest" not in parts or "settings" not in parts:
            raise ToolError("文档、图片或格式设置缺失。")

        settings = validate_figure_settings_dict(json.loads(parts["settings"].get_payload(decode=True)))
        manifest = json.loads(parts["manifest"].get_payload(decode=True))
        if not isinstance(manifest, list) or not 0 < len(manifest) <= 2000:
            raise ToolError("请选入 1 到 2000 张 PNG 图片。")

        if has_upload_doc:
            source_name = parts["document"].get_filename() or "文档.docx"
            safe_relative(source_name)
            if len(PurePosixPath(source_name).parts) != 1 or Path(source_name).suffix.lower() != ".docx":
                raise ToolError("请选择 .docx 文档。")
            source_bytes = parts["document"].get_payload(decode=True)
        else:
            md_job_id = parts["source_md_job_id"].get_payload(decode=True).decode("utf-8").strip()
            with self.server.jobs_lock:
                md_job = self.server.markdown_jobs.get(md_job_id)
            if not md_job:
                raise ToolError("第一步生成的文档会话已过期，请重新生成或直接上传 .docx。")
            with md_job["lock"]:
                md_job["seen"] = time.monotonic()
                source_name = md_job["docx"].name
                source_bytes = md_job["docx"].read_bytes()

        self.server.prune()
        with self.server.jobs_lock:
            if len(self.server.figure_jobs) >= 48:
                raise ToolError("本次会话任务较多，请重启本地服务后继续。")

        job_id = secrets.token_urlsafe(18)
        folder = self.server.directory / ("fig_" + job_id)
        images = folder / "images"
        images.mkdir(parents=True)
        try:
            source = folder / source_name
            source.write_bytes(source_bytes)
            seen: set[str] = set()
            for i, value in enumerate(manifest):
                relative = safe_relative(value)
                if relative.suffix.lower() != ".png" or value.casefold() in seen or f"image_{i}" not in parts:
                    raise ToolError("图片文件重复、缺失或格式不是 PNG。")
                seen.add(value.casefold())
                target = images.joinpath(*relative.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(parts[f"image_{i}"].get_payload(decode=True))
            plan = make_plan(source, images, settings)
            job = {
                "id": job_id,
                "folder": folder,
                "source": source,
                "images": images,
                "settings": settings,
                "lock": threading.Lock(),
                "seen": time.monotonic(),
            }
            with self.server.jobs_lock:
                self.server.figure_jobs[job_id] = job
            self.json_response({"ok": True, "report": self.server.format_figure_report(job, plan.report())})
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def do_POST(self) -> None:
        try:
            route = self.route()
            if self.headers.get("Origin") != self.server.origin:
                raise ToolError("请从启动器打开的页面进行操作。")
            if route == "api/figures/check":
                self.handle_figure_check()
                return
            limit = MAX_MARKDOWN_JSON if route in ("api/markdown/convert", "api/quick") else 1024 * 1024
            values = json.loads(self.read_body(limit))
            if not isinstance(values, dict):
                raise ToolError("请求格式无效。")
            if route == "api/quick":
                filename, data = download(values)
                self.send_bytes(data, "application/octet-stream", filename=filename)
            elif route == "api/markdown/config":
                self.json_response({"ok": True, "config": normalize_markdown_config(values)})
            elif route == "api/presets/save":
                name = str(values.get("name") or "").strip()
                cfg = values.get("config")
                if not isinstance(cfg, dict):
                    raise ToolError("方案配置无效。")
                description = str(values.get("description") or "").strip()
                overwrite = bool(values.get("overwrite", True))
                saved_path = save_preset(name, cfg, description=description, overwrite=overwrite)
                normalized, _ = load_preset(name)
                self.json_response(
                    {
                        "ok": True,
                        "name": name,
                        "path": str(saved_path),
                        "config": normalized,
                    }
                )
            elif route == "api/presets/delete":
                name = str(values.get("name") or "").strip()
                deleted_path = delete_preset(name)
                self.json_response({"ok": True, "name": name, "deleted": str(deleted_path)})
            elif route == "api/markdown/convert":
                self.handle_markdown_convert(values)
            elif route == "api/figures/config":
                self.json_response({"ok": True, "settings": asdict(validate_figure_settings_dict(values))})
            elif route == "api/figures/generate":
                with self.server.jobs_lock:
                    job = self.server.figure_jobs.get(values.get("job_id"))
                if not job:
                    raise ToolError("检查结果已过期，请重新检查。")
                with job["lock"]:
                    if job.get("generated"):
                        report = job["generated"]
                    else:
                        plan = make_plan(job["source"], job["images"], job["settings"])
                        output_folder = job["folder"] / "result"
                        output_folder.mkdir(exist_ok=True)
                        output = output_folder / (job["source"].stem + "_已插图.docx")
                        report = insert(plan, output)
                        bundle = output.with_suffix(".zip")
                        with ZipFile(bundle, "w", ZIP_DEFLATED) as archive:
                            for path in (output, Path(report["report_text"]), Path(report["report_json"])):
                                archive.write(path, path.name)
                        job.update(generated=report, docx=output, zip=bundle)
                    job["seen"] = time.monotonic()
                    result = self.server.format_figure_report(job, report)
                    result["output_name"] = job["docx"].name
                    result["verification"] = report["verification"]
                    self.json_response({"ok": True, "report": result})
            elif route == "api/stop":
                self.json_response({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                self.json_response({"ok": False, "error": "操作不存在。"}, 404)
        except (ToolError, OSError, ValueError, TypeError) as exc:
            self.json_response({"ok": False, "error": str(exc)}, 400)
        except Exception:
            self.json_response({"ok": False, "error": "处理未完成，请重启工具后再试。"}, 500)
