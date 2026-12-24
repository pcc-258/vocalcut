#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抖音纯人声管线：抖音链接 / 本地媒体 -> AI 分离 -> 纯人声视频。

用法示例：
    python vocals.py "https://v.douyin.com/xxxx/"
    python vocals.py "C:\\path\\to\\video.mp4" --model htdemucs
    python vocals.py "https://www.douyin.com/video/xxxx" --play

所有模型推理都在本机完成，不上传音频。
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
FFMPEG = TOOLS / "ffmpeg" / "bin" / "ffmpeg.exe"
FFPROBE = TOOLS / "ffmpeg" / "bin" / "ffprobe.exe"
MPV = TOOLS / "mpv" / "mpv.exe"
MPV_LUA = TOOLS / "mpv_toggle_audio.lua"
DYDL_FAST = ROOT / "dydl_fast.py"
OUT_ROOT = ROOT / "out"
DOWNLOADS = ROOT / "downloads"
MODELS_HOME = ROOT / "models"
LOGS_DIR = ROOT / "logs"
SEPARATION_ERROR_LOG = LOGS_DIR / "separation_errors.log"
GPU_DIR = ROOT / ".venv-gpu"
GPU_EXE = GPU_DIR / "Scripts" / "audio-separator.exe"
GPU_MODEL_DIR = MODELS_HOME / "audio-separator"
GPU_MODEL_FILE = "Kim_Vocal_2.onnx"
GPU_MODEL = "gpu_dml"
GPU_WORK = ROOT / "gpu_work"
GPU_AVAILABLE = GPU_EXE.is_file()
ROCM_DIR = ROOT / ".venv-rocm"
ROCM_PY = ROCM_DIR / "Scripts" / "python.exe"
ROCM_WORKER = ROOT / "rocm_worker.py"
ROCM_AVAILABLE = ROCM_PY.is_file() and ROCM_WORKER.is_file()
ROCM_MODELS = {"gpu_rocm": "htdemucs_ft", "gpu_rocm_fast": "htdemucs"}

# HuggingFace 缓存放在项目里，模型只下载一次。必须在 import demucs 之前设置。
os.environ.setdefault("HF_HOME", str(MODELS_HOME / "huggingface"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# ROCm is the only supported GPU backend. Kim_Vocal_2 is an ONNX model and the
# only ONNX Runtime GPU provider on Windows is DirectML, so that path is retired
# and no longer offered. ROCm runs Demucs htdemucs (fast) and htdemucs_ft (quality).
DEFAULT_MODEL = "gpu_rocm_fast" if ROCM_AVAILABLE else "htdemucs_ft"
MODEL_CHOICES = ("gpu_rocm_fast", "gpu_rocm", "htdemucs_ft", "htdemucs")

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".m4v", ".avi", ".flv", ".ts", ".wmv", ".mpg", ".mpeg"}
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
SUPPORTED_EXTS = VIDEO_EXTS | AUDIO_EXTS

ProgressFn = Callable[[int, str], None]
_SEPARATORS: dict[str, Any] = {}
_SEP_LOCK = threading.Lock()


class PipelineError(RuntimeError):
    """给用户看的、可直接展示的错误。"""


def _noop_progress(_pct: int, _msg: str) -> None:
    pass


def _log_separation_failure(backend: str, rc: int, tail_lines: list[str]) -> None:
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        with open(SEPARATION_ERROR_LOG, "a", encoding="utf-8") as fh:
            fh.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {backend} exit={rc}\n")
            fh.write("\n".join(tail_lines[-200:]) + "\n")
    except OSError:
        pass


def _run(cmd: list[Any], timeout: Optional[float] = None) -> subprocess.CompletedProcess:
    # Child processes (notably dydl, which prints Chinese titles/emojis) must emit UTF-8,
    # even when this process was started by pythonw without a console code page.
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PATH"] = str(TOOLS / "ffmpeg" / "bin") + os.pathsep + env.get("PATH", "")
    return subprocess.run(
        [str(c) for c in cmd],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
    )


def _tail(text: str, lines: int = 5) -> str:
    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text or "")
    rows = [r.strip() for r in text.splitlines() if r.strip()]
    return "\n".join(rows[-lines:])[:1200]


def _looks_like_douyin(text: str) -> bool:
    return ("douyin.com" in text or "iesdouyin.com" in text
            or re.search(r"(?<!\d)\d{19}(?!\d)", text) is not None)


_DOUYIN_MEDIA_PATH_RE = re.compile(
    r"(?i)(?:www\.|m\.)?(?:ies)?douyin\.com/(?:share/)?(video|note)/(\d+)"
)
_DOUYIN_MODAL_ID_RE = re.compile(r"(?i)[?&](?:modal_id|aweme_id|item_id)=(\d+)")
_DOUYIN_SHORT_LINK_RE = re.compile(r"(?i)(?:https?://)?v\.douyin\.com/([A-Za-z0-9_-]+)")


def canonicalize_douyin_input(raw: str) -> tuple[str, str]:
    """Normalize a Douyin share text / URL to a canonical target.

    Returns ``(target_url, aweme_id)``; aweme_id is empty for short links that
    still need to be resolved. Raises PipelineError with a *link* error (never a
    GPU error) for truncated IDs, note links and other unsupported targets.
    """
    text = str(raw or "").strip().replace("\u200b", "").replace("\ufeff", "")
    text = text.replace("\u3000", " ").replace("\xa0", " ")
    if not text:
        raise PipelineError("输入为空。")

    m = _DOUYIN_MEDIA_PATH_RE.search(text)
    if m:
        kind, vid = m.group(1).lower(), m.group(2)
        if kind == "note":
            raise PipelineError("这是抖音图文 / 笔记链接，目前只支持视频链接。请换一条视频的分享链接。")
        if len(vid) != 19:
            raise PipelineError(
                f"链接里的抖音视频 ID 不完整：应该是 19 位数字，这段里只有 {len(vid)} 位（{vid}）。\n"
                "请回抖音点「分享 → 复制链接」重新复制完整链接后再试。"
            )
        return f"https://www.douyin.com/video/{vid}", vid

    m = _DOUYIN_MODAL_ID_RE.search(text)
    if m:
        vid = m.group(1)
        if len(vid) != 19:
            raise PipelineError(
                f"链接里的 modal_id 不完整：应该是 19 位数字，这段里只有 {len(vid)} 位（{vid}）。"
                "请重新复制视频分享链接。"
            )
        return f"https://www.douyin.com/video/{vid}", vid

    if "douyin.com" in text and re.search(r"(?i)/video/", text):
        raise PipelineError("链接里 /video/ 后面不是 19 位数字视频 ID。请重新从抖音「分享 → 复制链接」复制。")

    m = _DOUYIN_SHORT_LINK_RE.search(text)
    if m:
        return f"https://v.douyin.com/{m.group(1)}/", ""

    m = re.search(r"(?<!\d)(\d{19})(?!\d)", text)
    if m:
        vid = m.group(1)
        return f"https://www.douyin.com/video/{vid}", vid

    if "douyin.com" in text or "iesdouyin.com" in text:
        raise PipelineError(
            "没认出这个抖音链接。请使用视频详情页 https://www.douyin.com/video/<19位ID>、"
            "v.douyin.com 短链、整段分享文本，或带 modal_id 的视频地址。"
        )
    raise PipelineError("输入里没有有效的抖音链接。请粘贴抖音「分享 → 复制链接」得到的链接或分享文本。")


def _short(text: str, limit: int = 70) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def probe_media(path: Path) -> dict[str, Any]:
    """用 ffprobe 读取媒体信息。"""
    r = _run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path], timeout=90)
    if r.returncode != 0:
        raise PipelineError(f"ffprobe 读取媒体失败：{_short(str(path))}\n{_tail(r.stderr)}")
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError as exc:
        raise PipelineError(f"ffprobe 输出无法解析：{exc}") from exc

    streams = data.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    video = next(
        (s for s in streams
         if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")),
        None,
    )
    fmt = data.get("format") or {}
    duration = 0.0
    for candidate in (fmt.get("duration"), (audio or {}).get("duration"), (video or {}).get("duration")):
        try:
            duration = float(candidate)
            if duration > 0:
                break
        except (TypeError, ValueError):
            continue
    return {
        "duration": duration,
        "has_audio": audio is not None,
        "has_video": video is not None,
        "video_codec": (video or {}).get("codec_name", ""),
        "audio_codec": (audio or {}).get("codec_name", ""),
        "width": (video or {}).get("width"),
        "height": (video or {}).get("height"),
    }


def _read_meta(out_dir: Path) -> Optional[dict[str, Any]]:
    try:
        meta = json.loads((out_dir / "meta.json").read_text(encoding="utf-8"))
        return meta if isinstance(meta, dict) else None
    except (OSError, ValueError):
        return None


def _write_meta(out_dir: Path, meta: dict[str, Any]) -> None:
    tmp = out_dir / "meta.json.tmp"
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out_dir / "meta.json")


def _outputs_exist(out_dir: Path, outputs: dict[str, str]) -> bool:
    return bool(outputs) and all((out_dir / rel).is_file() for rel in outputs.values())


def _cache_valid(out_dir: Path, meta: Optional[dict[str, Any]], source_key: str, model: str) -> bool:
    if not meta:
        return False
    if meta.get("source_key") != source_key or meta.get("model") != model:
        return False
    return _outputs_exist(out_dir, meta.get("outputs") or {})


def _result(out_dir: Path, meta: dict[str, Any]) -> dict[str, Any]:
    return {"out_dir": str(out_dir), "meta": meta, "cached": False}


def _safe_name(stem: str, limit: int = 64) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name:
        name = "media"
    return name[:limit].rstrip(" .") or "media"


def _out_dir_for_local(src: Path) -> Path:
    safe = _safe_name(src.stem)
    key = "local:" + str(src.resolve())
    candidate = OUT_ROOT / safe
    i = 2
    while candidate.exists():
        meta = _read_meta(candidate)
        if meta and meta.get("source_key") not in (None, key):
            candidate = OUT_ROOT / f"{safe}_{i}"
            i += 1
            continue
        break
    return candidate


def _load_separator(model: str) -> Any:
    with _SEP_LOCK:
        sep = _SEPARATORS.get(model)
        if sep is None:
            from demucs.api import Separator  # 延迟导入，避免 --help 也加载 torch
            sep = Separator(
                model=model,
                device="cpu",
                shifts=1,
                overlap=0.25,
                split=True,
                progress=False,
                # PyTorch already uses all CPU threads inside each operator (8 threads here).
                # Two independent segment workers add ~13% throughput without changing the model.
                jobs=2,
            )
            _SEPARATORS[model] = sep
        return sep


def _estimate_total_calls(separator: Any, length: int) -> Optional[int]:
    """估算 Demucs 回调里会收到多少次 state=end，仅用于进度条。"""
    try:
        models = getattr(separator.model, "models", None) or [separator.model]
        total = 0
        for sub in models:
            seg = separator._segment or getattr(sub, "segment", None)
            if not seg:
                return None
            seglen = int(float(seg) * separator.samplerate)
            stride = int((1 - separator._overlap) * seglen)
            if stride <= 0:
                return None
            total += math.ceil(length / stride)
        total *= max(1, int(separator._shifts or 1))
        return total or None
    except Exception:
        return None


def _write_wav_array(path: Path, arr: Any, sr: int) -> None:
    import numpy as np
    import soundfile as sf
    peak = float(np.abs(arr).max()) if arr.size else 0.0
    if peak > 0.999:
        arr = arr * (0.999 / peak)
    tmp = path.parent / (path.stem + ".part.wav")
    sf.write(str(tmp), arr.astype("float32"), sr, subtype="PCM_16", format="WAV")
    os.replace(tmp, path)


def _write_wav(path: Path, tensor: Any, sr: int) -> None:
    _write_wav_array(path, tensor.detach().cpu().float().numpy().T, sr)


def _separate_gpu(input_wav: Path, on_progress: ProgressFn = _noop_progress) -> tuple[Any, int]:
    """在 AMD/Intel Windows GPU 上通过 ONNX Runtime DirectML 运行 Kim_Vocal_2。

    返回 (波形 float32 [frames, channels], sample_rate)。work dir 强制 ASCII 路径，
    避免第三方 CLI 处理中文路径时出问题。
    """
    if not GPU_AVAILABLE:
        raise PipelineError(
            "GPU 分离环境还不存在（缺少 .venv-gpu）。可改用 CPU 模型，"
            "或按 README 的 GPU 环境安装说明配置。"
        )
    import soundfile as sf

    GPU_WORK.mkdir(parents=True, exist_ok=True)
    GPU_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="job_", dir=GPU_WORK))
    try:
        in_ascii = work / "input.wav"
        out_dir = work / "out"
        out_dir.mkdir()
        shutil.copyfile(input_wav, in_ascii)
        try:
            info = sf.info(str(in_ascii))
            seconds = float(info.frames) / max(1, int(info.samplerate))
        except Exception:
            seconds = 60.0

        cmd = [
            str(GPU_EXE), str(in_ascii),
            "--use_directml",
            "--model_filename", GPU_MODEL_FILE,
            "--single_stem", "Vocals",
            "--output_format", "WAV",
            "--use_soundfile",
            "--model_file_dir", str(GPU_MODEL_DIR),
            "--output_dir", str(out_dir),
        ]
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PATH"] = str(TOOLS / "ffmpeg" / "bin") + os.pathsep + env.get("PATH", "")
        # 本机 RX 9070 XT 实测约 0.07 秒推理 / 秒音频；加上模型加载与写入的估计值。
        est_seconds = max(6.0, seconds * 0.075 + 4.0)
        pct_last = 16
        t0 = time.time()
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1, env=env,
            )
        except OSError as exc:
            raise PipelineError(f"无法启动 GPU 分离器：{exc}") from exc
        tail: list[str] = []
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                tail.append(line.rstrip())
                if len(tail) > 80:
                    del tail[:40]
                elapsed = time.time() - t0
                pct = min(93, 16 + int(77 * elapsed / est_seconds))
                if pct > pct_last:
                    pct_last = pct
                    on_progress(pct, "GPU 加速分离人声（DirectML）…")
            rc = proc.wait()
        except Exception:
            proc.kill()
            raise
        if rc != 0:
            raise PipelineError(
                "GPU 分离失败（DirectML）。\n"
                + _tail("\n".join(tail[-30:]), 12)
                + "\n可以改用「GPU 质量（ROCm · htdemucs_ft）」再试，或更新显卡驱动。"
            )
        candidates = sorted(out_dir.glob("*Vocals*.wav")) or sorted(out_dir.glob("*.wav"))
        if not candidates:
            raise PipelineError("GPU 分离完成但没有找到输出 WAV。")
        values, sr_out = sf.read(str(candidates[0]), dtype="float32", always_2d=True)
        values = values[:, :2]
        if values.shape[1] == 1:
            values = _repeat_channels(values)
        return values, int(sr_out)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _separate_rocm(input_wav: Path, out_dir: Path, demucs_model: str,
                   on_progress: ProgressFn = _noop_progress) -> None:
    """Run Demucs on the ROCm PyTorch GPU through .venv-rocm/rocm_worker.py."""
    if not ROCM_AVAILABLE:
        raise PipelineError(
            "ROCm GPU 环境不存在（缺少 .venv-rocm）。请按 README 的 ROCm 安装步骤配置 .venv-rocm；"
            "也可以先在命令行用 CPU 模型 --model htdemucs_ft。"
        )
    GPU_WORK.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="rocm_", dir=GPU_WORK))
    proc = None
    try:
        in_ascii = work / "input.wav"
        result_dir = work / "result"
        result_dir.mkdir()
        shutil.copyfile(input_wav, in_ascii)
        cmd = [
            str(ROCM_PY), str(ROCM_WORKER),
            "--input", str(in_ascii),
            "--output-dir", str(result_dir),
            "--model", demucs_model,
        ]
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["HF_HOME"] = str(MODELS_HOME / "huggingface")
        env["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1, env=env,
            )
        except OSError as exc:
            raise PipelineError(f"无法启动 ROCm 分离器：{exc}") from exc
        tail: list[str] = []
        last_pct = 15
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip()
            if not line:
                continue
            if line.startswith("PROGRESS "):
                try:
                    pct = max(16, min(94, int(line.split()[1])))
                except (IndexError, ValueError):
                    pct = last_pct
                if pct > last_pct:
                    last_pct = pct
                    on_progress(pct, f"ROCm GPU 分离人声（{demucs_model}）…")
                continue
            if line.startswith("STATUS "):
                continue
            tail.append(line)
            if len(tail) > 400:
                del tail[:200]
        rc = proc.wait()
        if rc != 0:
            _log_separation_failure(f"ROCm/{demucs_model}", rc, tail)
            raise PipelineError(
                f"ROCm GPU 分离失败（退出码 {rc}）。\n"
                + _tail("\n".join(tail[-30:]), 14)
                + "\n可以改用另一档 ROCm 模型再试（GPU 极速 / GPU 质量），或更新 AMD 显卡驱动。"
                + "\n完整输出已写入 logs\\separation_errors.log。"
            )
        for name in ("vocals.wav", "accompaniment.wav"):
            src = result_dir / name
            if not src.is_file():
                raise PipelineError(f"ROCm 分离完成但缺少 {name}。")
            os.replace(src, out_dir / name)
        on_progress(95, "写出人声 / 伴奏 WAV…")
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        shutil.rmtree(work, ignore_errors=True)


def _mux_vocals_mp4(src: Path, vocals_wav: Path, dst: Path) -> None:
    part = dst.parent / (dst.stem + ".part.mp4")
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", src, "-i", vocals_wav,
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-disposition:a:0", "default",
        "-movflags", "+faststart", "-map_metadata", "-1",
        "-metadata:s:a:0", "title=AI vocals",
        "-metadata:s:a:0", "language=chi",
        part,
    ]
    r = _run(cmd, timeout=1800)
    if r.returncode != 0:
        part.unlink(missing_ok=True)
        raise PipelineError(f"生成纯人声 MP4 失败：\n{_tail(r.stderr)}")
    os.replace(part, dst)


def _mux_bypass_mkv(src: Path, vocals_wav: Path, dst: Path) -> None:
    part = dst.parent / (dst.stem + ".part.mkv")
    common = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", src, "-i", vocals_wav,
        "-map", "0:v:0", "-map", "1:a:0", "-map", "0:a:0?",
        "-c:v", "copy",
        "-c:a:0", "aac", "-b:a:0", "192k",
        "-disposition:a:0", "default", "-disposition:a:1", "0",
        "-map_metadata", "-1",
        "-metadata:s:a:0", "title=AI 人声（旁路）",
        "-metadata:s:a:1", "title=原始音轨",
        "-metadata:s:a:0", "language=chi",
        "-metadata:s:a:1", "language=chi",
    ]
    # 原音轨优先直接复制；个别容器/编码 MKV 不收时再转 AAC。
    r = _run(common + ["-c:a:1", "copy", part], timeout=1800)
    if r.returncode != 0:
        r = _run(common + ["-c:a:1", "aac", "-b:a:1", "192k", part], timeout=1800)
        if r.returncode != 0:
            part.unlink(missing_ok=True)
            raise PipelineError(f"生成双音轨旁路版失败：\n{_tail(r.stderr)}")
    os.replace(part, dst)


def process_media(
    source: Path,
    out_dir: Path,
    meta_fields: dict[str, Any],
    model: str,
    on_progress: ProgressFn = _noop_progress,
    force: bool = False,
) -> dict[str, Any]:
    """把任意本地媒体分离成纯人声，结果写入 out_dir。"""
    source = source.resolve()
    out_dir = out_dir.resolve()
    source_key = str(meta_fields.get("source_key") or ("local:" + str(source)))

    meta = _read_meta(out_dir)
    if not force and _cache_valid(out_dir, meta, source_key, model):
        assert meta is not None
        on_progress(100, "已有处理结果，直接复用")
        res = _result(out_dir, meta)
        res["cached"] = True
        return res

    if not source.is_file():
        raise PipelineError(f"找不到输入文件：{source}")
    if not FFMPEG.is_file() or not FFPROBE.is_file():
        raise PipelineError("缺少 ffmpeg/ffprobe，请先运行 setup.ps1。")

    out_dir.mkdir(parents=True, exist_ok=True)
    temp_in = out_dir / "_input.wav"
    t_start = time.perf_counter()
    try:
        on_progress(10, "读取媒体信息…")
        info = probe_media(source)
        if not info["has_audio"]:
            raise PipelineError("这个文件里没有音轨，无法分离。")
        has_video = source.suffix.lower() in VIDEO_EXTS and info["has_video"]

        on_progress(12, "提取音轨（44.1kHz 立体声）…")
        r = _run([
            FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-i", source, "-map", "0:a:0?", "-vn", "-sn", "-dn",
            "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", temp_in,
        ], timeout=1800)
        if r.returncode != 0 or not temp_in.is_file():
            raise PipelineError(f"提取音轨失败：\n{_tail(r.stderr)}")
        t_after_extract = time.perf_counter()

        import soundfile as sf

        data, sr = sf.read(str(temp_in), dtype="float32", always_2d=True)
        data = data[:, :2]
        if data.shape[1] == 1:
            data = _repeat_channels(data)
        length = data.shape[0]
        t_sep_start = time.perf_counter()

        if model == GPU_MODEL:
            on_progress(15, "GPU 加速分离人声（DirectML）…")
            gpu_vocals, sr_out = _separate_gpu(temp_in, on_progress)
            if sr_out != sr:
                raise PipelineError(f"GPU 模型输出采样率 {sr_out} 与输入 {sr} 不一致。")
            n = min(len(data), len(gpu_vocals))
            vocals_arr = gpu_vocals[:n].copy()
            accompaniment_arr = data[:n].copy() - vocals_arr
            del gpu_vocals
            on_progress(95, "写出人声 / 伴奏 WAV…")
            _write_wav_array(out_dir / "vocals.wav", vocals_arr, sr_out)
            _write_wav_array(out_dir / "accompaniment.wav", accompaniment_arr, sr_out)
            del vocals_arr, accompaniment_arr, data
            gc.collect()
        elif model in ROCM_MODELS:
            on_progress(15, f"ROCm GPU 分离人声（{ROCM_MODELS[model]}）…")
            last_exc: Optional[PipelineError] = None
            for attempt in (1, 2):
                try:
                    _separate_rocm(temp_in, out_dir, ROCM_MODELS[model], on_progress)
                    last_exc = None
                    break
                except PipelineError as exc:
                    last_exc = exc
                    if attempt == 1:
                        on_progress(15, "ROCm 分离遇到异常，正在自动重试一次…")
                        time.sleep(0.5)
            if last_exc is not None:
                raise last_exc
            del data
            gc.collect()
        else:
            import torch

            on_progress(15, "加载 CPU 模型（首次会下载权重）…")
            separator = _load_separator(model)
            total_calls = _estimate_total_calls(separator, length)
            counter = {"done": 0, "last_pct": -1}
            counter_lock = threading.Lock()

            def _callback(event: dict[str, Any]) -> None:
                if event.get("state") != "end":
                    return
                with counter_lock:
                    counter["done"] += 1
                    done = counter["done"]
                    if total_calls:
                        pct = 16 + int(79 * min(1.0, done / total_calls))
                        pct = min(pct, 94)
                    else:
                        pct = 50
                    if pct <= counter["last_pct"]:
                        return
                    counter["last_pct"] = pct
                on_progress(pct, f"CPU 分离人声（{model}，请稍候）…")

            separator.update_parameter(callback=_callback, progress=False, jobs=2)
            on_progress(16, f"CPU 分离人声（{model}，请稍候）…")
            wave = torch.from_numpy(data.T.copy())
            origin, stems = separator.separate_tensor(wave, sr)
            vocals = stems.get("vocals")
            if vocals is None:
                raise PipelineError("模型输出中没有 vocals 音轨。")
            accompaniment = origin - vocals
            sr_out = int(separator.samplerate)
            del stems, origin, wave, data
            gc.collect()

            on_progress(95, "写出人声 / 伴奏 WAV…")
            _write_wav(out_dir / "vocals.wav", vocals, sr_out)
            _write_wav(out_dir / "accompaniment.wav", accompaniment, sr_out)
            del vocals, accompaniment
            gc.collect()
        t_after_sep = time.perf_counter()
        outputs: dict[str, str] = {
            "vocals_wav": "vocals.wav",
            "accompaniment_wav": "accompaniment.wav",
        }

        if has_video:
            on_progress(96, "合成纯人声 MP4（画面直接复制）…")
            _mux_vocals_mp4(source, out_dir / "vocals.wav", out_dir / "vocals.mp4")
            on_progress(98, "合成双音轨旁路版 MKV…")
            _mux_bypass_mkv(source, out_dir / "vocals.wav", out_dir / "vocals_bypass.mkv")
            outputs["video"] = "vocals.mp4"
            outputs["bypass_mkv"] = "vocals_bypass.mkv"
        t_after_mux = time.perf_counter()

        meta = {
            **meta_fields,
            "source_key": source_key,
            "model": model,
            "created": int(time.time()),
            "duration": round(float(info.get("duration") or 0), 3),
            "width": info.get("width"),
            "height": info.get("height"),
            "video_codec": info.get("video_codec"),
            "has_video": has_video,
            "outputs": outputs,
            "seconds": {
                "download": meta_fields.get("download_seconds"),
                "extract": round(t_after_extract - t_start, 2),
                "separate": round(t_after_sep - t_sep_start, 2),
                "mux": round(t_after_mux - t_after_sep, 2),
                "total": round(time.perf_counter() - t_start, 2),
            },
        }
        _write_meta(out_dir, meta)
        on_progress(100, "完成")
        return _result(out_dir, meta)
    finally:
        for leftover in (temp_in, out_dir / "vocals.part.wav", out_dir / "accompaniment.part.wav",
                         out_dir / "vocals.part.mp4", out_dir / "vocals_bypass.part.mkv"):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass


def _repeat_channels(data: Any) -> Any:
    import numpy as np
    return np.repeat(data, 2, axis=1)


def download_douyin(target: str, on_progress: ProgressFn = _noop_progress) -> dict[str, Any]:
    """用 dydl 解析并下载无水印抖音视频（分享页解析，无需登录）。"""
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    on_progress(2, "解析并下载抖音视频…")
    cmd = [sys.executable, str(DYDL_FAST), "-o", str(DOWNLOADS), "--json", target]
    try:
        r = _run(cmd, timeout=900)
    except subprocess.TimeoutExpired as exc:
        raise PipelineError("抖音视频下载超时（15 分钟）。请稍后重试或检查网络。") from exc
    if r.returncode != 0:
        err = _tail(r.stderr) or _tail(r.stdout)
        raise PipelineError(
            "抖音视频解析/下载失败。\n"
            + (err or "dydl 没有返回错误信息")
            + "\n提示：确认是公开视频的分享链接（可在抖音点“分享 → 复制链接”）；"
              "若接口变化，请更新 dydl。"
        )

    text = (r.stdout or "").strip()
    data = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start >= 0:
            try:
                data, _end = json.JSONDecoder().raw_decode(text[start:])
            except json.JSONDecodeError:
                data = None
    if not isinstance(data, dict) or not data.get("file"):
        raise PipelineError("dydl 下载完成但输出无法解析：\n" + _tail(text))

    path = Path(str(data["file"]))
    if not path.is_absolute():
        path = ROOT / path
    if not path.is_file():
        raise PipelineError(f"dydl 报告的文件不存在：{path}")
    data["file"] = str(path.resolve())
    on_progress(8, "视频下载完成")
    return data


def process_url(
    raw: str,
    model: str = DEFAULT_MODEL,
    out_root: Optional[Path] = None,
    on_progress: ProgressFn = _noop_progress,
    force: bool = False,
) -> dict[str, Any]:
    raw = raw.strip()
    if not raw:
        raise PipelineError("输入为空。")
    target, known_id = canonicalize_douyin_input(raw)
    out_root = (out_root or OUT_ROOT).resolve()
    on_progress(1, "检查链接…")

    # 网址里已经带 19 位 aweme_id（/video/<id>、?modal_id=<id>、分享文本等）时，先查缓存。
    if known_id:
        aweme_id = known_id
        out_dir = out_root / f"douyin_{aweme_id}"
        meta = _read_meta(out_dir)
        if not force and _cache_valid(out_dir, meta, f"douyin:{aweme_id}", model):
            assert meta is not None
            on_progress(100, "已有处理结果，直接复用")
            res = _result(out_dir, meta)
            res["cached"] = True
            return res

    t_download = time.perf_counter()
    info = download_douyin(target, on_progress)
    download_seconds = round(time.perf_counter() - t_download, 2)
    aweme_id = str(info.get("aweme_id") or (info.get("media") or {}).get("aweme_id") or known_id)
    if not aweme_id:
        raise PipelineError("未能从 dydl 结果中识别视频 ID。")
    out_dir = out_root / f"douyin_{_safe_name(aweme_id, 40)}"
    meta_fields = {
        "source_key": f"douyin:{aweme_id}",
        "source_url": target,
        "aweme_id": aweme_id,
        "title": str(info.get("title") or aweme_id),
        "author": str(info.get("author") or ""),
        "source_file": str(info["file"]),
        "download_seconds": download_seconds,
    }
    return process_media(
        Path(info["file"]), out_dir, meta_fields, model, on_progress, force=force,
    )


def process_local_file(
    path: Path,
    model: str = DEFAULT_MODEL,
    out_root: Optional[Path] = None,
    on_progress: ProgressFn = _noop_progress,
    force: bool = False,
) -> dict[str, Any]:
    src = Path(path).expanduser()
    if not src.is_file():
        raise PipelineError(f"找不到文件：{src}")
    src = src.resolve()
    root = (out_root or OUT_ROOT).resolve()
    out_dir = root / _safe_name(src.stem)
    key = "local:" + str(src)
    i = 2
    while out_dir.exists():
        meta = _read_meta(out_dir)
        if meta and meta.get("source_key") not in (None, key):
            out_dir = out_dir.parent / f"{_safe_name(src.stem)}_{i}"
            i += 1
            continue
        break
    meta_fields = {"source_key": key, "source_file": str(src), "title": src.stem}
    return process_media(
        src, out_dir, meta_fields, model, on_progress, force=force,
    )


def _expand(raws: list[str]) -> list[tuple[str, str]]:
    """返回 ("url"|"file", 值) 列表。"""
    items: list[tuple[str, str]] = []
    for raw in raws:
        text = raw.strip().strip('"').strip("'")
        if not text:
            continue
        p = Path(os.path.expandvars(os.path.expanduser(text)))
        if p.exists():
            if p.is_dir():
                found = sorted(
                    f for f in p.rglob("*")
                    if f.is_file() and f.suffix.lower() in SUPPORTED_EXTS
                    and OUT_ROOT not in f.resolve().parents and "downloads" not in f.parts
                )
                if not found:
                    raise PipelineError(f"目录里没有支持的视频/音频文件：{p}")
                items.extend(("file", str(f)) for f in found)
            elif p.is_file():
                items.append(("file", str(p)))
            else:
                raise PipelineError(f"不支持的文件类型：{p.suffix or '(无扩展名)'}")
        elif _looks_like_douyin(text):
            items.append(("url", text))
        elif text.lower().startswith(("http://", "https://")):
            raise PipelineError("目前网址输入只支持抖音链接（www.douyin.com / v.douyin.com / 分享文本）。")
        else:
            raise PipelineError(f"找不到文件，也不像抖音链接：{_short(text)}")
    return items


def _play_files(results: list[dict[str, Any]]) -> None:
    targets: list[str] = []
    for res in results:
        meta = res.get("meta") or {}
        out_dir = Path(res["out_dir"])
        outputs = meta.get("outputs") or {}
        for key in ("bypass_mkv", "video", "vocals_wav"):
            if outputs.get(key):
                targets.append(str(out_dir / outputs[key]))
                break
    if not targets:
        print("没有可播放的结果。", file=sys.stderr)
        return
    if not MPV.is_file():
        print("找不到 mpv，无法自动播放。请运行 setup.ps1。", file=sys.stderr)
        return
    cmd = [
        str(MPV), "--keep-open=yes", "--really-quiet",
        "--title=AI 人声版：按 A 切换人声/原声",
    ]
    if MPV_LUA.is_file():
        cmd.append(f"--script={MPV_LUA}")
    cmd.extend(targets)
    print("即将用 mpv 播放（按 A 键切换 AI 人声 / 原始音轨；Q 退出）…")
    try:
        subprocess.run(cmd)
    except KeyboardInterrupt:
        pass


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="抖音纯人声助手：给抖音链接或本地视频，分离出只保留人声的视频。"
    )
    parser.add_argument("inputs", nargs="*", help="抖音链接/分享文本，或本地视频/音频文件/目录")
    parser.add_argument("--model", choices=MODEL_CHOICES, default=DEFAULT_MODEL,
                        help=f"分离模型：gpu_rocm_fast=ROCm GPU + htdemucs（默认，极速）；"
                             f"gpu_rocm=ROCm GPU + htdemucs_ft（质量，更重）；"
                             f"htdemucs_ft/htdemucs=CPU（仅命令行排错用）。"
                             f"当前默认 {DEFAULT_MODEL}")
    parser.add_argument("--force", action="store_true", help="忽略已有结果，重新分离")
    parser.add_argument("--play", action="store_true", help="处理完后用 mpv 播放（按 A 切换人声/原声）")
    args = parser.parse_args(argv)

    raws = list(args.inputs)
    if not raws:
        print("抖音纯人声助手")
        print("支持：抖音链接 / 带链接的分享文本，或本地视频/音频文件路径。")
        try:
            typed = input("粘贴链接，或把文件拖到这里后按回车：").strip()
        except EOFError:
            typed = ""
        if not typed:
            print("没有输入，已退出。")
            return 2
        raws = [typed]

    try:
        items = _expand(raws)
    except PipelineError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    if not FFMPEG.is_file():
        print("缺少 tools/ffmpeg，请先运行 setup.ps1。", file=sys.stderr)
        return 2

    results: list[dict[str, Any]] = []
    failures = 0
    for kind, value in items:
        print(f"\n===== {(value if kind == 'file' else _short(value, 90))} =====", flush=True)
        last = {"msg": "", "pct": -1}

        def report(pct: int, msg: str, _last=last) -> None:
            pct = int(pct)
            if msg != _last["msg"] or pct >= _last["pct"] + 5 or pct == 100:
                print(f"[{pct:3d}%] {msg}", flush=True)
                _last["msg"] = msg
                _last["pct"] = pct

        try:
            if kind == "url":
                res = process_url(value, model=args.model, on_progress=report, force=args.force)
            else:
                res = process_local_file(Path(value), model=args.model, on_progress=report, force=args.force)
            results.append(res)
            meta = res["meta"]
            print(f"完成（{'复用缓存' if res.get('cached') else '新处理'}）：{res['out_dir']}")
            for label, key in (("纯人声视频", "video"), ("双音轨旁路版", "bypass_mkv"),
                               ("人声 WAV", "vocals_wav"), ("伴奏 WAV", "accompaniment_wav")):
                rel = (meta.get("outputs") or {}).get(key)
                if rel:
                    print(f"  {label}：{Path(res['out_dir']) / rel}")
        except PipelineError as exc:
            failures += 1
            print(f"失败：{exc}", file=sys.stderr)
        except KeyboardInterrupt:
            print("\n已中断。", file=sys.stderr)
            return 130
        except Exception as exc:  # 意外错误保留类型，方便排查
            failures += 1
            print(f"失败（意外错误 {type(exc).__name__}）：{exc}", file=sys.stderr)

    if args.play and results:
        _play_files(results)
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已中断。", file=sys.stderr)
        sys.exit(130)
