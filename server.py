#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抖音纯人声助手的本地 Web 服务（仅监听 127.0.0.1）。

启动后打开 http://127.0.0.1:18765/ ，粘贴抖音链接即可处理并在网页里直接播放。
浏览器扩展 / 用户脚本只是打开带 ?url= 的这个页面，不需要额外权限。
"""

from __future__ import annotations

import argparse
import io
import json
import os
import queue
import re
import secrets
import socket
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import vocals
import storage

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
HOST = "127.0.0.1"
DEFAULT_PORT = 18765
MOBILE_PORT = 18766
MAX_BODY = 200_000
MOBILE_TOKEN_PATH = ROOT / "mobile_token.txt"
_MOBILE_TOKEN = ""

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()
_queue: queue.Queue[str] = queue.Queue()
_worker_started = False

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".mp4": "video/mp4",
    ".mkv": "video/x-matroska",
    ".wav": "audio/wav",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}


def get_mobile_token() -> str:
    """Persistent pairing code for the LAN mobile listener (never committed)."""
    global _MOBILE_TOKEN
    if _MOBILE_TOKEN:
        return _MOBILE_TOKEN
    try:
        token = MOBILE_TOKEN_PATH.read_text(encoding="utf-8").strip()
        if len(token) >= 16:
            _MOBILE_TOKEN = token
            return token
    except OSError:
        pass
    token = secrets.token_urlsafe(24)
    try:
        MOBILE_TOKEN_PATH.write_text(token + "\n", encoding="utf-8")
    except OSError:
        pass
    _MOBILE_TOKEN = token
    return token


def _rfc1918(ip: str) -> bool:
    try:
        p = [int(x) for x in ip.split(".")]
        if len(p) != 4:
            return False
        return (p[0] == 10 or (p[0] == 172 and 16 <= p[1] <= 31)
                or (p[0] == 192 and p[1] == 168))
    except ValueError:
        return False


def _lan_ipv4s() -> list[str]:
    """Best-effort LAN IPv4 candidates; prefers 192.168.x.x (usual home/office Wi-Fi)."""
    found: set[str] = set()
    try:
        for info in socket.gethostbyname_ex(socket.gethostname())[2]:
            if _rfc1918(info):
                found.add(info)
    except OSError:
        pass
    if not found:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))
            found.add(s.getsockname()[0])
            s.close()
        except OSError:
            pass
    only_192 = sorted(ip for ip in found if ip.startswith("192.168."))
    if only_192:
        return only_192
    return sorted(found)


def mobile_urls() -> list[str]:
    token = get_mobile_token()
    return [f"http://{ip}:{MOBILE_PORT}/m?t={quote(token)}" for ip in _lan_ipv4s()]


def _qr_png(url: str) -> bytes | None:
    try:
        import qrcode
        qr = qrcode.QRCode(box_size=8, border=2)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()
    except Exception:
        return None


def _public_job(job: dict) -> dict:
    keys = ("id", "state", "progress", "message", "title", "author", "duration",
            "error", "files", "created", "finished", "model", "seconds",
            "out_dir", "has_original")
    return {k: job.get(k) for k in keys}


def _ensure_worker() -> None:
    global _worker_started
    if _worker_started:
        return
    _worker_started = True
    threading.Thread(target=_worker, name="vocals-worker", daemon=True).start()


def _has_active_jobs() -> bool:
    with _jobs_lock:
        return any(j.get("state") in ("queued", "running") for j in _jobs.values())


def _worker() -> None:
    while True:
        job_id = _queue.get()
        with _jobs_lock:
            job = _jobs.get(job_id)
        if job is None:
            _queue.task_done()
            continue

        def report(pct: int, msg: str) -> None:
            with _jobs_lock:
                cur = _jobs.get(job_id)
                if cur is None or cur.get("state") in ("done", "error"):
                    return
                cur["progress"] = max(0, min(100, int(pct)))
                cur["message"] = msg

        try:
            with _jobs_lock:
                job["state"] = "running"
                job["message"] = "准备中…"
            res = vocals.process_url(job["text"], model=job["model"], on_progress=report)
            meta = res["meta"]
            files = dict(meta.get("outputs") or {})
            source_file = meta.get("source_file")
            has_original = bool(source_file and Path(source_file).is_file())
            with _jobs_lock:
                job.update(
                    state="done",
                    progress=100,
                    message="完成",
                    title=str(meta.get("title") or job["text"]),
                    author=str(meta.get("author") or ""),
                    duration=meta.get("duration"),
                    files=files,
                    out_dir=str(res["out_dir"]),
                    seconds=meta.get("seconds"),
                    source_file=source_file if has_original else None,
                    has_original=has_original,
                    finished=time.time(),
                )
            try:
                storage.cleanup()
            except Exception:
                pass
        except Exception as exc:  # noqa: BLE001 - 错误要显示给用户
            message = str(exc) if isinstance(exc, vocals.PipelineError) else f"{type(exc).__name__}: {exc}"
            with _jobs_lock:
                job.update(
                    state="error",
                    error=message,
                    message="处理失败",
                    finished=time.time(),
                )
        finally:
            _queue.task_done()


def _safe_download_name(title: str, suffix: str) -> str:
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title or "video")
    base = re.sub(r"\s+", " ", base).strip(" .")[:50].rstrip(" .") or "video"
    return f"{base}_{suffix}"


def _open_folder(path: Path) -> bool:
    """Open a specific folder in Windows Explorer (called from a localhost button)."""
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
        return True
    except Exception:
        return False


def make_server(port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    """Create the loopback HTTP server (used by CLI main and the tray app)."""
    _ensure_worker()
    httpd = ThreadingHTTPServer((HOST, port), Handler)
    httpd.daemon_threads = True
    try:
        storage.cleanup()
    except Exception:
        pass
    return httpd


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "DouyinVocals/1.0"

    def log_message(self, fmt: str, *args) -> None:  # 保持终端清爽
        pass

    # ---------- helpers ----------
    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
        self.close_connection = True

    def _error_json(self, status: int, message: str) -> None:
        self._send_json({"error": message}, status)

    def _send_png(self, data: bytes, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
        self.close_connection = True

    def _serve_file(self, path: Path, download_name: str | None = None) -> None:
        try:
            size = path.stat().st_size
        except OSError:
            self._error_json(404, "文件不存在。")
            return
        ctype = CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
        start, end = 0, size - 1
        status = 200
        range_header = self.headers.get("Range")
        if range_header and size > 0:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if m:
                a, b = m.group(1), m.group(2)
                if a == "" and b != "":
                    start = max(0, size - int(b))
                    end = size - 1
                else:
                    start = int(a) if a else 0
                    end = int(b) if b else size - 1
                    end = min(end, size - 1)
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.close_connection = True
                    return
                status = 206

        length = (end - start + 1) if size > 0 else 0
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Expose-Headers", "Content-Range, Content-Length, Accept-Ranges")
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download_name:
            self.send_header(
                "Content-Disposition",
                "attachment; filename=\"download" + path.suffix + "\"; filename*=UTF-8''" + quote(download_name),
            )
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if self.command == "HEAD" or length <= 0:
            return
        try:
            with path.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _static(self, rel: str) -> None:
        path = (WEB_DIR / rel).resolve()
        try:
            path.relative_to(WEB_DIR.resolve())
        except ValueError:
            self._error_json(404, "Not found")
            return
        if not path.is_file():
            self._error_json(404, "Not found")
            return
        self._serve_file(path)

    # ---------- routing ----------
    def do_GET(self) -> None:  # noqa: N802
        self._handle()

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle()

    def _handle(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            self._static("index.html")
            return
        if path == "/app.js":
            self._static("app.js")
            return
        if path == "/style.css":
            self._static("style.css")
            return
        if path in ("/settings", "/settings.html"):
            self._static("settings.html")
            return
        if path == "/settings.js":
            self._static("settings.js")
            return
        if path in ("/batch", "/batch.html"):
            self._static("batch.html")
            return
        if path == "/batch.js":
            self._static("batch.js")
            return
        if path in ("/m", "/mobile", "/mobile.html"):
            self._static("mobile.html")
            return
        if path == "/mobile.js":
            self._static("mobile.js")
            return
        if path == "/mobile.css":
            self._static("mobile.css")
            return
        if path == "/icon.png":
            self._static("icon.png")
            return
        if path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            return
        if path == "/api/health":
            self._send_json({"ok": True, "name": "douyin-vocals", "version": "1.0"})
            return
        if path == "/api/settings":
            self._send_json({"settings": storage.load_settings(), "stats": storage.get_stats()})
            return
        if path == "/api/mobile":
            urls = mobile_urls()
            self._send_json({"port": MOBILE_PORT, "urls": urls, "primary": urls[0] if urls else None})
            return
        if path == "/api/mobile/qr.png":
            urls = mobile_urls()
            png = _qr_png(urls[0]) if urls else None
            if not png:
                self._error_json(404, "没有可用的局域网地址，或二维码组件不可用。")
                return
            self._send_png(png)
            return

        if path.startswith("/api/jobs/"):
            rest = path[len("/api/jobs/"):].strip("/").split("/")
            job_id = rest[0]
            with _jobs_lock:
                job = dict(_jobs[job_id]) if job_id in _jobs else None
            if job is None:
                self._error_json(404, "任务不存在（本地服务可能重启过），请重新提交链接。")
                return
            if len(rest) == 1:
                self._send_json(_public_job(job))
                return
            if job.get("state") != "done" or not job.get("out_dir"):
                self._error_json(409, "任务还没完成。")
                return
            out_dir = Path(job["out_dir"])
            files = job.get("files") or {}
            action = rest[1]
            if action == "video":
                rel = files.get("video")
                if not rel or not (out_dir / rel).is_file():
                    self._error_json(404, "没有可播放的视频结果。")
                    return
                self._serve_file(out_dir / rel)
                return
            if action == "audio":
                rel = files.get("vocals_wav")
                if not rel or not (out_dir / rel).is_file():
                    self._error_json(404, "没有可播放的纯人声音频。")
                    return
                self._serve_file(out_dir / rel)
                return
            if action == "original":
                source_file = job.get("source_file")
                if not source_file or not Path(source_file).is_file():
                    self._error_json(404, "找不到这条视频的原文件，无法切换原声。")
                    return
                self._serve_file(Path(source_file))
                return
            if action == "file":
                variant = (query.get("variant") or ["mp4"])[0]
                key = {"mp4": "video", "mkv": "bypass_mkv", "wav": "vocals_wav",
                       "accompaniment": "accompaniment_wav"}.get(variant)
                rel = files.get(key) if key else None
                if not rel or not (out_dir / rel).is_file():
                    self._error_json(404, "没有这个下载项。")
                    return
                ext = Path(rel).suffix.lower()
                suffix = {
                    "video": "AI人声" + ext, "bypass_mkv": "双音轨旁路" + ext,
                    "vocals_wav": "人声" + ext, "accompaniment_wav": "伴奏" + ext,
                }[key]
                name = _safe_download_name(job.get("title") or "video", suffix)
                self._serve_file(out_dir / rel, download_name=name)
                return
            self._error_json(404, "Not found")
            return

        self._error_json(404, "Not found")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        job_folder_match = re.fullmatch(r"/api/jobs/[0-9a-f]+/open-folder", parsed.path)
        if parsed.path not in ("/api/jobs", "/api/settings", "/api/cleanup", "/api/open-folder") and not job_folder_match:
            self._error_json(404, "Not found")
            return
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            self._error_json(415, "请求必须是 application/json。")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            self._error_json(413, "请求内容太大或为空。")
            return
        try:
            raw = self.rfile.read(length).decode("utf-8")
            payload = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._error_json(400, "请求不是合法的 JSON。")
            return
        if not isinstance(payload, dict):
            self._error_json(400, "请求格式错误。")
            return

        if job_folder_match:
            job_id = job_folder_match.group(0).split("/")[3]
            with _jobs_lock:
                job = _jobs.get(job_id)
            if not job or not job.get("out_dir") or not Path(job["out_dir"]).is_dir():
                self._error_json(404, "找不到这个结果的文件夹。")
                return
            if not _open_folder(Path(job["out_dir"])):
                self._error_json(500, "打不开文件夹。")
                return
            self._send_json({"ok": True})
            return
        if parsed.path == "/api/open-folder":
            target = payload.get("target")
            if target == "out":
                folder = storage.OUT_ROOT
            elif target == "downloads":
                folder = storage.DOWNLOADS
            else:
                self._error_json(400, "不支持的位置。")
                return
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            if not _open_folder(folder):
                self._error_json(500, "打不开文件夹。")
                return
            self._send_json({"ok": True})
            return

        if parsed.path == "/api/settings":
            try:
                storage.save_settings(payload)
            except ValueError as exc:
                self._error_json(400, str(exc))
                return
            deferred = _has_active_jobs()
            summary = None if deferred else storage.cleanup()
            self._send_json({
                "settings": storage.load_settings(),
                "stats": storage.get_stats(),
                "cleanup": summary,
                "deferred": deferred,
            })
            return
        if parsed.path == "/api/cleanup":
            deferred = _has_active_jobs()
            summary = None if deferred else storage.cleanup()
            self._send_json({
                "settings": storage.load_settings(),
                "stats": storage.get_stats(),
                "cleanup": summary,
                "deferred": deferred,
            })
            return

        text = str(payload.get("text") or "").strip()
        model = str(payload.get("model") or vocals.DEFAULT_MODEL)
        if not text:
            self._error_json(400, "请先粘贴抖音链接或分享文本。")
            return
        if len(text) > 5000:
            self._error_json(400, "输入太长了，只需要粘贴链接或分享文本。")
            return
        try:
            target, _known_id = vocals.canonicalize_douyin_input(text)
        except vocals.PipelineError as exc:
            self._error_json(400, str(exc))
            return
        if model not in vocals.MODEL_CHOICES:
            self._error_json(400, "不支持的模型。")
            return

        job_id = uuid.uuid4().hex[:16]
        job = {
            "id": job_id,
            "text": target,
            "model": model,
            "state": "queued",
            "progress": 0,
            "message": "排队中…",
            "title": "",
            "author": "",
            "duration": None,
            "error": "",
            "files": {},
            "created": time.time(),
            "finished": None,
        }
        with _jobs_lock:
            # 只保留最近 50 个任务的内存记录
            if len(_jobs) >= 50:
                oldest = sorted(_jobs.values(), key=lambda j: j.get("created") or 0)[:1]
                for old in oldest:
                    if old.get("state") in ("done", "error"):
                        _jobs.pop(old["id"], None)
            _jobs[job_id] = job
        _ensure_worker()
        _queue.put(job_id)
        self._send_json(_public_job(job), 202)


class MobileHandler(Handler):
    """Restricted HTTP surface for phones on the same LAN.

    Every data/API request needs the pairing token printed on the PC settings
    page. Only job creation + reading job results are exposed; settings,
    folder-opening and arbitrary local paths are not.
    """

    def _authorized(self) -> bool:
        parsed = urlparse(self.path)
        supplied = self.headers.get("X-VocalCut-Token") or ""
        if not supplied:
            supplied = (parse_qs(parsed.query).get("t") or [""])[0]
        return bool(supplied and secrets.compare_digest(supplied, get_mobile_token()))

    def _handle(self) -> None:
        path = urlparse(self.path).path
        if path in ("/", "/index.html", "/m", "/mobile", "/mobile.html"):
            self._static("mobile.html")
            return
        if path in ("/mobile.js", "/mobile.css", "/style.css", "/icon.png", "/favicon.ico"):
            super()._handle()
            return
        if path == "/api/health":
            super()._handle()
            return
        if path.startswith("/api/"):
            if not self._authorized():
                self._error_json(401, "需要手机配对访问码：请用电脑「存储与设置」页的二维码重新打开。")
                return
            if path.startswith("/api/jobs/") and not path.rstrip("/").endswith("/open-folder"):
                super()._handle()
                return
            self._error_json(403, "手机页面只能提交任务和查看结果。")
            return
        self._error_json(404, "Not found")

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._error_json(401, "需要手机配对访问码：请用电脑「存储与设置」页的二维码重新打开。")
            return
        if urlparse(self.path).path != "/api/jobs":
            self._error_json(403, "手机页面只能提交任务。")
            return
        super().do_POST()


def make_mobile_server(port: int = MOBILE_PORT) -> ThreadingHTTPServer:
    """LAN-only listener for the phone page. Requires the pairing token."""
    get_mobile_token()
    httpd = ThreadingHTTPServer(("0.0.0.0", port), MobileHandler)
    httpd.daemon_threads = True
    return httpd


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="抖音纯人声助手本地 Web 服务")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"端口（默认 {DEFAULT_PORT}）")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args(argv)

    if not (WEB_DIR / "index.html").is_file():
        print("缺少 web/index.html，项目文件不完整。", file=sys.stderr)
        return 2
    if not vocals.FFMPEG.is_file():
        print("缺少 tools/ffmpeg，请先运行 setup.ps1 安装。", file=sys.stderr)
        return 2

    url = f"http://{HOST}:{args.port}/"
    try:
        httpd = make_server(args.port)
    except OSError as exc:
        winerr = getattr(exc, "winerror", None)
        print(f"无法监听 {HOST}:{args.port}：{exc}", file=sys.stderr)
        if winerr in (10048, 10013):
            print(f"端口可能被占用或被系统保留。若助手已经在运行，直接打开 {url} 即可。", file=sys.stderr)
        return 1
    print("=" * 58)
    print(" 抖音纯人声助手 已启动")
    print(f" 在浏览器打开：{url}")
    print(" 把抖音链接/分享文本粘进去，处理完可在页内直接播放。")
    print(" 保持这个窗口开着；按 Ctrl+C 或直接关掉窗口即可停止。")
    print("=" * 58, flush=True)

    if not args.no_browser:
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\n正在停止…")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
