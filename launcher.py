#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tiny GUI launcher compiled to DouyinVocals.exe by PyInstaller (no console)."""

from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
URL = "http://127.0.0.1:18765/"
CREATE_NO_WINDOW = 0x08000000


def _message(text: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, text, "抖音纯人声助手", 0x10)
    except Exception:
        pass


def _helper_alive() -> bool:
    try:
        with urllib.request.urlopen(URL + "api/health", timeout=1.2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("name") == "douyin-vocals"
    except Exception:
        return False


def main() -> int:
    if _helper_alive():
        # Already running in the tray: just bring the UI back up.
        webbrowser.open(URL)
        return 0

    pythonw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    tray_app = ROOT / "tray_app.py"
    if not pythonw.is_file() or not tray_app.is_file():
        _message(
            "抖音纯人声助手没有安装完整。\n\n"
            f"项目目录：{ROOT}\n"
            "请运行该目录下的 setup.cmd 重新安装后再试。"
        )
        return 1

    try:
        subprocess.Popen(
            [str(pythonw), str(tray_app)],
            cwd=str(ROOT),
            creationflags=CREATE_NO_WINDOW,
            close_fds=True,
        )
    except OSError as exc:
        _message(f"无法启动抖音纯人声助手：\n{exc}")
        return 1

    # Give the tray app a moment to boot the local server. It opens the UI itself.
    for _ in range(36):
        time.sleep(0.25)
        if _helper_alive():
            return 0

    _message("抖音纯人声助手启动超时。\n\n详情见项目目录下的 logs\\tray.log。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
