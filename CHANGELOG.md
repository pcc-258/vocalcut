# Changelog

## v1.5.2 — 2026-12-27

- Downloads now probe CDN `line=0..4` and use the fastest line; the 100.5 MB
  long video dropped from ~170 s to ~11.2 s with an identical SHA-256. Live
  byte progress is polled into the job message (no more stuck-at-2% UI).
- All processing child processes (`ffmpeg`, ROCm worker, dydl, mpv) launch with
  `CREATE_NO_WINDOW`, so no console windows pop up over games.
- Recommendation-page double audio: gate any additional playing `<video>`
  elements through silent Web Audio gain while inline mode is active, and
  restore them on exit. Extension 1.6.2.

## v1.5.1 — 2026-12-27

- Fix feed edge case found in real testing: swiping to a live / non-video feed
  card (no aweme id) while in vocal mode now exits inline mode and restores the
  original audio instead of leaving the panel/voice active. Extension 1.6.1.

## v1.5.0 — 2026-12-27

- Inline playback now uses **Web Audio routing** instead of toggling
  `video.muted`: the original `<video>` keeps Douyin's own mute state, while
  gain nodes switch between original audio and the separated vocal WAV.
  This fixes mute state leaking to the next feed video. Extension version 1.6.0.
- Local media responses now include CORS headers so the cross-origin vocal WAV
  can be routed through `createMediaElementSource` with `crossOrigin=anonymous`.

## v1.4.0 — 2026-12-25

- **GPU backend switched to ROCm only**: default is now `gpu_rocm_fast`
  (ROCm PyTorch + Demucs `htdemucs`), quality is `gpu_rocm` (`htdemucs_ft`).
  `Kim_Vocal_2` / ONNX / DirectML are retired and removed from the page, CLI
  choices, setup and docs (Kim is ONNX; Windows has no ROCm ONNX Runtime).
- URL input is canonicalized and validated before any download; 18-digit /
  truncated IDs, note links and unknown Douyin URLs now get a clear *link*
  error instead of a GPU error. Added tests.
- ROCm separation failures now log full output to `logs/separation_errors.log`
  and retry once automatically; progress messages include the real exit code.
- Floating page button is now **off by default** (it covered Douyin's volume
  controls). Enable it from the popup toggle; when shown it can be dragged
  anywhere (position saved in `chrome.storage.local`) and hidden with ×.
- Popup gets a “在抖音页面显示『♪ 纯人声』悬浮按钮” setting.

## v1.3.0 — 2026-12-21

- **Phone / LAN web version**: a second listener on port 18766 (`/m?t=…`)
  serves a touch-friendly page for submitting a Douyin share link, watching the
  PC-GPU-processed result and switching 纯人声版 / 原声版 on the phone.
- Pairing token (`mobile_token.txt`, git-ignored) is baked into a QR code shown
  in 存储与设置 → 手机局域网访问. The phone listener exposes only job submission
  and job reading, not settings/folder actions.
- New `qrcode` dependency; `/api/mobile` and `/api/mobile/qr.png` endpoints.
- README explains why true in-app real-time audio replacement is not possible
  on iOS/Android and documents the LAN fallback + firewall tips.

## v1.2.0 — 2026-12-20

- Batch multi-select in the popup: on list-like Douyin pages (collections,
  search results, profile grids) it discovers video links and lets you tick
  several to process as one queue.
- New `/batch` queue page with per-video progress and 查看 / 切换音轨 links.
- `/?job=<id>` result loading on the helper page.
- Default rolling storage now **100 videos / 20480 MB (20 GB)**.
- Extension version 1.3.0.

## v1.1.0 — 2026-12-20

- **In-page vocal mode**: the extension now keeps Douyin's own video and controls,
  mutes it, and plays a time-synced vocal track from the local helper. A small
  bottom-right panel switches between 「纯人声版」 and 「原声版」.
- **Recommendation / following feeds**: reads the active feed slide's
  `[data-e2e="feed-active-video"]` / `data-e2e-vid` instead of requiring a
  `/video/<id>` detail URL.
- Popup now offers 「页内处理当前视频」 as the primary action and keeps
  「改用独立助手页处理」 as a fallback.
- New `/api/jobs/<id>/audio` route serving the pure-vocal WAV for in-page sync.
- Extension version 1.2.0; added bottom-right progress panel and auto-exit when
  swiping to the next feed video.

## v1.0.0 — 2026-12-20

Initial public release.

- Local HTML/JS helper UI for paste-a-Douyin-link → vocals-only video.
- GPU-only separation modes: DirectML `Kim_Vocal_2` (default) and optional ROCm
  `htdemucs_ft`.
- In-page 「纯人声版 / 原声版」 switch without downloading.
- Automatic save + one-click Explorer folder buttons.
- Rolling media cache: max retained videos and max total media size.
- Chrome extension (toolbar action + floating button on Douyin pages).
- Multi-connection HTTP Range downloader for larger videos.
- Stage timings shown after each job.
