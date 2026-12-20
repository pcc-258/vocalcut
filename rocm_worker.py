#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Demucs separation on the ROCm PyTorch GPU (.venv-rocm).

Called as a subprocess by vocals.py. Writes vocals.wav and accompaniment.wav
into --output-dir and emits simple PROGRESS / STATUS lines on stdout.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(ROOT / "models" / "huggingface"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def _estimate_total(separator, length: int):
    try:
        models = getattr(separator.model, "models", None) or [separator.model]
        total = 0
        for sub in models:
            seg = separator._segment or getattr(sub, "segment", None)
            if not seg:
                return None
            stride = int((1 - separator._overlap) * int(float(seg) * separator.samplerate))
            if stride <= 0:
                return None
            total += math.ceil(length / stride)
        return (total * max(1, int(separator._shifts or 1))) or None
    except Exception:
        return None


def _save_wav(path: Path, arr, sr: int) -> None:
    import numpy as np
    import soundfile as sf
    peak = float(np.abs(arr).max()) if arr.size else 0.0
    if peak > 0.999:
        arr = arr * (0.999 / peak)
    tmp = path.with_name(path.stem + ".part.wav")
    sf.write(str(tmp), arr.astype("float32"), sr, subtype="PCM_16", format="WAV")
    os.replace(tmp, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--model", default="htdemucs_ft")
    args = parser.parse_args()

    import numpy as np
    import soundfile as sf
    import torch

    if not torch.cuda.is_available():
        print("ERROR: torch.cuda.is_available() is False (ROCm GPU not available)", flush=True)
        return 3

    from demucs.api import Separator

    print("STATUS 加载 ROCm 模型…", flush=True)
    separator = Separator(
        model=args.model, device="cuda", shifts=1, overlap=0.25,
        split=True, progress=False, jobs=0,
    )
    print("STATUS 模型已加载，开始分离…", flush=True)
    data, sr = sf.read(args.input, dtype="float32", always_2d=True)
    data = data[:, :2]
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    wave = torch.from_numpy(data.T.copy())
    total = _estimate_total(separator, data.shape[0])
    state = {"done": 0, "last": 0}
    lock = threading.Lock()

    def callback(event):
        if event.get("state") != "end":
            return
        with lock:
            state["done"] += 1
            pct = 20 + int(75 * min(1.0, state["done"] / total)) if total else 55
            pct = min(pct, 94)
            if pct <= state["last"]:
                return
            state["last"] = pct
        print(f"PROGRESS {pct}", flush=True)

    separator.update_parameter(callback=callback, progress=False, jobs=0)
    origin, stems = separator.separate_tensor(wave, sr)
    vocals = stems.get("vocals")
    if vocals is None:
        print("ERROR: model output has no vocals stem", flush=True)
        return 4
    accompaniment = origin - vocals
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _save_wav(out_dir / "vocals.wav", vocals.detach().cpu().float().numpy().T, int(separator.samplerate))
    _save_wav(out_dir / "accompaniment.wav", accompaniment.detach().cpu().float().numpy().T, int(separator.samplerate))
    print("DONE " + json.dumps({"seconds": round(time.time(), 2), "sr": int(separator.samplerate)}), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # keep a clear line in the helper output for the parent
        print(f"ERROR: {type(exc).__name__}: {exc}", flush=True)
        raise
