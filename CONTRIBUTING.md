# Contributing to VocalCut

Thanks for taking a look! Issues and pull requests are welcome.

## Before you start

- Use a Windows 11 x64 machine with Python 3.12 to run the full app.
- For AI-engine changes, please include the GPU/CPU model and a before/after timing
  (a short test clip is enough) in the PR description.
- Do not commit `.venv*`, `models/`, `downloads/`, `out/`, `tools/ffmpeg/`,
  `tools/mpv/`, `settings.json`, `DouyinVocals.exe`, or logs.

## Local checks

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m py_compile vocals.py server.py storage.py tray_app.py launcher.py rocm_worker.py dydl_fast.py
```

## Pull requests

- Keep changes focused and explain the user-facing result.
- Update `README.md` when behavior, installation, or model choices change.
- Separation quality is subjective: please state what you listened for
  (speech clarity, music bleed, artifacts) rather than only quoting a number.

By contributing, you agree your code is released under the MIT license in `LICENSE`.
