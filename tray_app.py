#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Desktop (tray) mode for 抖音纯人声助手.

Run by DouyinVocals.exe through pythonw.exe, so there is no console window.
It starts the local web helper and opens the browser UI; the tray icon lets you
reopen the UI or quit the helper.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
URL = "http://127.0.0.1:18765/"
LOGS = ROOT / "logs"
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")


def _redirect_streams() -> None:
    """pythonw has no console; make print()/warnings safe by logging to a file."""
    try:
        LOGS.mkdir(parents=True, exist_ok=True)
        stream = open(LOGS / "tray.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
    except OSError:
        pass


def _message(text: str, error: bool = True) -> None:
    try:
        import ctypes
        flags = 0x10 if error else 0x40
        ctypes.windll.user32.MessageBoxW(0, text, "抖音纯人声助手", flags)
    except Exception:
        pass


def _helper_alive() -> bool:
    try:
        with urllib.request.urlopen(URL + "api/health", timeout=1.5) as resp:
            import json
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("name") == "douyin-vocals"
    except Exception:
        return False


def _hold_mutex() -> object | None:
    """Return a mutex handle if we are the first tray instance, or None."""
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Local\\DouyinVocalsHelperTray")
        if not handle:
            return object()  # cannot create mutex; continue without single-instance guard
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return None
        return handle
    except Exception:
        return object()


def main(argv: list[str] | None = None) -> int:
    _redirect_streams()
    argv = list(sys.argv[1:] if argv is None else argv)
    no_browser = "--no-browser" in argv

    if _helper_alive():
        if not no_browser:
            webbrowser.open(URL)
        return 0

    mutex = _hold_mutex()
    if mutex is None:
        if not no_browser:
            webbrowser.open(URL)
        return 0

    httpd = None
    mobile_httpd = None
    try:
        import server
        try:
            httpd = server.make_server(server.DEFAULT_PORT)
        except OSError as exc:
            _message(
                "无法启动本地助手：端口 18765 被其他程序占用。\n\n"
                "请关掉占用该端口的程序后重试。\n"
                f"（{exc}）"
            )
            return 1

        threading.Thread(
            target=httpd.serve_forever,
            kwargs={"poll_interval": 0.25},
            name="vocals-http",
            daemon=True,
        ).start()

        try:
            mobile_httpd = server.make_mobile_server(server.MOBILE_PORT)
            threading.Thread(
                target=mobile_httpd.serve_forever,
                kwargs={"poll_interval": 0.25},
                name="vocals-mobile-http",
                daemon=True,
            ).start()
        except OSError as exc:
            print(f"mobile LAN listener not started (port {server.MOBILE_PORT}): {exc}", flush=True)
            mobile_httpd = None

        if not no_browser:
            threading.Timer(0.7, lambda: webbrowser.open(URL)).start()

        import pystray
        from PIL import Image

        image = Image.open(ROOT / "assets" / "app.png")

        def open_ui(icon=None, item=None) -> None:
            webbrowser.open(URL)

        def open_settings(icon=None, item=None) -> None:
            webbrowser.open(URL + "settings")

        def quit_app(icon, item=None) -> None:
            try:
                if httpd is not None:
                    httpd.shutdown()
                    httpd.server_close()
                if mobile_httpd is not None:
                    mobile_httpd.shutdown()
                    mobile_httpd.server_close()
            except Exception:
                pass
            try:
                icon.stop()
            except Exception:
                pass

        menu = pystray.Menu(
            pystray.MenuItem("打开处理界面", open_ui, default=True),
            pystray.MenuItem("存储与设置…", open_settings),
            pystray.MenuItem("正在运行 · 127.0.0.1:18765", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", quit_app),
        )
        icon = pystray.Icon("douyin-vocals", image, "抖音纯人声助手 · 运行中", menu=menu)
        icon.run()
        return 0
    except Exception:
        detail = traceback.format_exc()
        try:
            LOGS.mkdir(parents=True, exist_ok=True)
            (LOGS / "tray.log").open("a", encoding="utf-8").write(detail + "\n")
        except OSError:
            pass
        _message("抖音纯人声助手启动失败。\n\n详情见项目目录下的 logs\\tray.log。")
        return 1
    finally:
        if httpd is not None:
            try:
                httpd.shutdown()
                httpd.server_close()
            except Exception:
                pass
        if mobile_httpd is not None:
            try:
                mobile_httpd.shutdown()
                mobile_httpd.server_close()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
