#!/usr/bin/env python3
"""Cross-platform launcher (macOS / Windows / Linux) for the local TypeCraft workbench server."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parent


def state_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "TypeCraft"
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "TypeCraft"
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "TypeCraft"


STATE = state_dir()
SESSION = STATE / "session.json"


@contextmanager
def process_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import msvcrt

        handle = lock_path.open("a+b")
        try:
            handle.seek(0)
            if handle.tell() == 0 and lock_path.stat().st_size == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            handle.close()
    else:
        import fcntl

        with lock_path.open("w", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield


def _safe_chmod(path: Path, mode: int) -> None:
    if os.name != "nt":
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def active_session() -> str | None:
    try:
        info = json.loads(SESSION.read_text(encoding="utf-8"))
        url = info["url"]
        parsed = urlsplit(url)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.path.startswith("/s/"):
            return None
        with urlopen(url + "api/health", timeout=1) as response:
            health = json.load(response)
        if (
            health.get("application") == "typecraft"
            and health.get("pid") == info["pid"]
            and info.get("project") == str(ROOT)
        ):
            return url
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def serve() -> None:
    sys.path.insert(0, str(ROOT))
    from server import WorkbenchServer

    STATE.mkdir(parents=True, exist_ok=True)
    _safe_chmod(STATE, 0o700)
    with tempfile.TemporaryDirectory(prefix="typecraft-") as directory:
        port_file = STATE / "port.json"
        try:
            preferred_port = json.loads(port_file.read_text(encoding="utf-8"))["port"]
            if not isinstance(preferred_port, int) or not 1024 <= preferred_port <= 65535:
                preferred_port = 0
        except (OSError, ValueError, KeyError, TypeError):
            preferred_port = 0

        server = WorkbenchServer(directory, SESSION, preferred_port)
        port_file.write_text(json.dumps({"port": server.server_port}), encoding="utf-8")
        value = {"url": server.url, "pid": os.getpid(), "project": str(ROOT)}
        temporary = SESSION.with_suffix(f".{os.getpid()}.tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            _safe_chmod(temporary, 0o600)
            json.dump(value, handle)
        temporary.replace(SESSION)

        def idle_watch() -> None:
            while True:
                time.sleep(30)
                if time.monotonic() - server.last_activity > 7200:
                    server.shutdown()
                    return

        threading.Thread(target=idle_watch, daemon=True).start()
        try:
            server.serve_forever(poll_interval=0.3)
        finally:
            server.server_close()
            try:
                if json.loads(SESSION.read_text(encoding="utf-8")).get("pid") == os.getpid():
                    SESSION.unlink()
            except (OSError, ValueError):
                pass


def open_url(url: str) -> None:
    if sys.platform == "darwin":
        try:
            subprocess.run(["/usr/bin/open", url], check=True)
            return
        except OSError:
            pass
    elif os.name == "nt":
        try:
            os.startfile(url)  # type: ignore[attr-defined]
            return
        except OSError:
            pass
    webbrowser.open(url)


def launch(open_browser: bool = True) -> str:
    STATE.mkdir(parents=True, exist_ok=True)
    _safe_chmod(STATE, 0o700)
    with process_lock(STATE / "launch.lock"):
        url = active_session()
        if not url:
            cmd = [sys.executable, "-I", "-S", "-B", str(ROOT / "launcher.py"), "--serve"]
            kwargs: dict = {
                "cwd": ROOT,
                "stdin": subprocess.DEVNULL,
            }
            if os.name == "nt":
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
                kwargs["creationflags"] = flags
            else:
                kwargs["start_new_session"] = True
            with (STATE / "service.log").open("ab") as log:
                kwargs["stdout"] = log
                kwargs["stderr"] = log
                process = subprocess.Popen(cmd, **kwargs)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                url = active_session()
                if url:
                    break
                if process.poll() is not None:
                    break
                time.sleep(0.1)
            if not url:
                raise RuntimeError("本地服务未能启动，日志位于：" + str(STATE / "service.log"))
        if open_browser:
            open_url(url)
        return url


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="启动 TypeCraft 成稿工作台（Markdown 排版与批量插图）。")
    parser.add_argument("--serve", action="store_true", help="在前台运行本地 HTTP 服务")
    parser.add_argument("--no-browser", action="store_true", help="仅启动服务并输出访问地址")
    args = parser.parse_args(argv)
    try:
        if args.serve:
            serve()
            return 0
        url = launch(not args.no_browser)
        print(url if args.no_browser else "已打开 TypeCraft 成稿工作台页面。再次双击会回到同一服务。")
        return 0
    except Exception as exc:
        print("启动未完成：" + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
