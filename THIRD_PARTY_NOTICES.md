# Third-party notices

VocalCut's own source code is MIT licensed (see `LICENSE`). It builds on the
following open-source projects, which keep their own licenses:

| Project | Used for | License |
|---|---|---|
| [Demucs](https://github.com/facebookresearch/demucs) | CPU separation + ROCm GPU separation (`htdemucs`, `htdemucs_ft`) | MIT |
| [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator) | DirectML engine for `Kim_Vocal_2` | MIT |
| [dydl](https://github.com/zahT3/dydl) | Resolving and downloading Douyin videos | MIT |
| [PyTorch](https://pytorch.org/) | CPU inference + optional ROCm GPU runtime | BSD-3-Clause |
| [ONNX Runtime](https://onnxruntime.ai/) (`onnxruntime-directml`) | DirectML inference | MIT |
| [ffmpeg](https://ffmpeg.org/) | Audio extraction, muxing, ffprobe | LGPL/GPL (build dependent) |
| [mpv](https://mpv.io/) | Optional playback of dual-track MKV | GPL-2.0-or-later (build dependent) |
| [pystray](https://github.com/moses-palmer/pystray) | System tray icon | LGPL-3.0 |
| [Pillow](https://python-pillow.org/) | Icons and tray image | MIT-CMU |
| [PyInstaller](https://pyinstaller.org/) | Building the no-console launcher | GPL-2.0-or-later with a special exception for bundled apps |

`setup.ps1` downloads portable ffmpeg and mpv binaries from their upstream
distributors at install time; they are not redistributed in this repository.
Model weights are downloaded on first use from HuggingFace.

Douyin is a trademark of its respective owner. This project is an unofficial
personal-use tool and is not affiliated with or endorsed by Douyin or ByteDance.
