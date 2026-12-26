# VocalCut

**抖音视频纯人声助手 · 本地 GPU 去配乐，只留人声**

[![CI](https://github.com/pcc-258/vocalcut/actions/workflows/ci.yml/badge.svg)](https://github.com/pcc-258/vocalcut/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Platform: Windows 11](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D4)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB)

> 贴一条抖音链接 → 本地 GPU AI 去掉背景音乐 → 浏览器里对比「纯人声版 / 原声版」→ 自动保存，旧的自动清理。

VocalCut 是一个 Windows 本地工具：它下载公开的抖音视频，用 AI 把音乐/伴奏与人声分开，然后在一个本地网页播放器里并排比较原声和纯人声版本。所有推理都在这台电脑上完成，不上传音频，不需要登录任何 AI 服务。视频画面直接复制、不重编码。

![VocalCut 界面截图](docs/screenshot.png)

---

## 它能做什么

- **只留人声，画面不动**：原视频流直接 copy，只替换音轨；同时输出双音轨 MKV 用于外部播放器对比。
- **静默处理**：ffmpeg / ROCm / dydl 等所有子进程都用 `CREATE_NO_WINDOW` 启动，不会弹黑框抢游戏焦点。
- **页面里即时切换「纯人声版 / 原声版」**：同一个播放器、同一进度位置，点一下切换，不用下载任何东西。
- **GPU 加速**：
  - 默认 **GPU 极速**：Windows 原生 ROCm PyTorch + Demucs `htdemucs`。94 秒视频分离约 9–15 秒。
  - 可选 **GPU 质量**：ROCm + Demucs `htdemucs_ft`（更重，约 20 秒）。
  - GPU 后端**只用 ROCm**；不使用 `Kim_Vocal_2`：它是 ONNX 模型，而 Windows 上没有可用的 ROCm ONNX Runtime 后端，无法在 ROCm 上运行。
  - 页面只提供 GPU 模式，CPU 型号仅保留命令行排错入口。
- **一条抖音链接就能跑**：支持 `www.douyin.com/video/…`、`v.douyin.com` 短链、整段分享文本、带 `modal_id` 的页面地址。
- **Chrome / Edge 内嵌模式**：在**推荐页 / 关注页 / 视频页**点扩展图标（可选悬浮按钮：默认关闭，可在弹窗里开启、拖动或隐藏），右下角显示进度；完成后**不跳转、不新开播放器**，继续用抖音自己的画面和控制条，右下角小面板切「纯人声版 / 原声版」。推荐页直接读取正在播放的 `data-e2e-vid`，不需要先点进详情页。
- **批量多选**：在合集 / 搜索结果 / 作者主页等有视频链接的页面，扩展弹窗会列出「本页发现的 N 个视频」，勾选一批后进入本地批量队列（`/batch`）按顺序 GPU 处理；完成后逐条「查看 / 切换音轨」。
- **手机局域网访问**：同一 Wi-Fi 下，用手机扫描「存储与设置」里的二维码，打开 `http://<电脑局域网IP>:18766/m?t=…`；在手机浏览器粘贴抖音 App 的分享链接，处理仍由电脑 GPU 完成，结果可在手机页面切「纯人声版 / 原声版」。
- **自动保存 + 快速打开位置**：成品自动保存到 `out\`，页面显示保存路径；按钮直接打开成品文件夹 / 原视频位置。
- **滚动清理，不攒垃圾**：设置「最多保留最近 N 个视频」和/或「缓存总大小上限」，每次处理完自动删最旧的成品及其原视频缓存。
- **多连接下载**：大文件（≥8 MB）自动用 8 个 HTTP Range 连接分段下载再合并；故障自动回退单连接。
- **下载自动选最快 CDN 线**：先探测 `line=0..4` 的吞吐量再选最快线路；下载时界面显示实时字节/MB 进度。
- **每段耗时可见**：结果卡片显示 下载 / 提取 / 分离 / 合成 各自耗时。
- **缓存复用**：同一视频 + 同一模型再次提交直接秒出。

---

## 环境要求

| 项目 | 要求 |
|---|---|
| 系统 | Windows 10 / 11 x64 |
| Python | 3.12 x64（安装时勾选 Add to PATH） |
| 浏览器 | Chrome / Edge（本地界面与可选内嵌扩展） |
| 显卡 | 支持 ROCm 的 AMD GPU（Windows 11）；**已在 AMD Radeon RX 9070 XT 上实测**。NVIDIA / Intel 未验证/不支持 |
| 磁盘 | `.venv` 约 1 GB + ROCm 环境 `.venv-rocm` 约 6 GB + Demucs 权重约 0.4 GB（首次使用按需下载） |
| 网络 | 首次安装、首次使用模型权重、下载抖音视频时需要联网 |

> ROCm 仅适用于受支持的 AMD GPU（如 RX 9070 XT / gfx1201），并且需要 Windows 11 与足够新的 AMD 驱动。详见下文 [ROCm GPU 环境](#rocm-gpu-环境)。

---

## 快速开始

```powershell
git clone https://github.com/pcc-258/vocalcut.git
cd vocalcut
.\setup.cmd
```

`setup.cmd` / `setup.ps1` 是幂等的首次安装脚本，会：

1. 创建 `.venv` 并安装 Python 依赖（Demucs、dydl、PyInstaller、pystray 等，版本锁在 `requirements.txt`）；
2. 检查 `.venv-rocm` 是否存在（ROCm 环境约 6 GB，需按 [ROCm GPU 环境](#rocm-gpu-环境) 手动配置，setup 不会自动安装）；
3. 下载便携版 **ffmpeg**（gyan.dev）与 **mpv**（shinchiro 的 Windows 构建）到 `tools\`；
4. 用 PyInstaller 打包无控制台的 `DouyinVocals.exe` 启动器；
5. 在桌面创建粉橙色麦克风图标的「抖音纯人声助手」快捷方式。

> GPU 模式需要 `.venv-rocm`；缺失时默认会退回 CPU `htdemucs_ft`（很慢），请先按下方 ROCm 章节配置。

安装完成后：

1. 双击桌面 **「抖音纯人声助手」**（或项目目录的 `DouyinVocals.exe`）。
   没有黑框：右下角任务栏（可能在 `^` 里）会出现麦克风托盘图标，浏览器自动打开 <http://127.0.0.1:18765/>。
2. 把抖音链接或整段分享文本贴进输入框，点 **「只留人声」**（或 `Ctrl+Enter`）。
3. 等进度条走完，页面里直接播放结果。
   - 点播放器上方的 **「纯人声版 / 原声版」** 切换音轨，不用下载；
   - 点 **「📁 打开成品文件夹」** 在资源管理器里打开自动保存位置；
   - 想备份文件时再展开 **「下载 / 另存为（可选）」**。

关闭页面不会退出助手；再双击桌面图标或托盘图标可重新打开页面。彻底退出：右键托盘小麦克风 →「退出」。

### Chrome / Edge 扩展（可选）

扩展给抖音页面加一个工具栏弹窗和一个**可选**的悬浮按钮（默认关闭；在弹窗底部勾选后可显示；显示后可随意拖动，点右上角 × 可再次隐藏）。扩展不把模型塞进浏览器，只是把当前正在播放的视频发给本地助手，并在**当前页面内**接管声音。

1. 先启动桌面的「抖音纯人声助手」。
2. Chrome 地址栏打开 `chrome://extensions/`（Edge 是 `edge://extensions/`）。
3. 打开右上角「开发者模式」。
4. 点「加载已解压的扩展程序」，选择仓库里的 **`extension`** 文件夹。
5. 把扩展开启/固定到工具栏，刷新抖音网页。

使用：

1. 打开抖音的推荐页（`https://www.douyin.com/?recommend=1`）、关注页（`https://www.douyin.com/follow`）或任意视频详情页，让目标视频正在播放（**不用点进详情页**）。
2. 点工具栏粉橙麦克风图标 → 弹窗显示绿色「本地助手已启动」→ 点 **「页内处理当前视频」**。（页面悬浮按钮默认关闭，不再挡音量；需要时在弹窗底部勾选「在抖音页面显示『♪ 纯人声』悬浮按钮」，开启后可拖动。）
3. 页面右下角出现小进度面板（解析/下载 → GPU 分离 → 合成）。完成后仍有抖音的画面和控制条：
- **「纯人声版」**：用 Web Audio 把原视频音频旁路，播放与本视频 `currentTime` 同步的纯人声音频；
   - **「原声版」**：恢复抖音原始声音；
   - `✕`：退出内嵌模式并恢复原声。
4. 在推荐流里**滑到下一条视频时会自动退出**上一条的人声模式并恢复原声（新视频还没有处理，需要再点一次扩展图标；若开启了悬浮按钮也可点它）。

细节：

- 当前视频 ID 来自可见的 `[data-e2e="feed-active-video"]` 元素的 `data-e2e-vid` 属性；详情页会优先用该元素，读不到时退回 URL 里的 19 位 ID。**推荐页 / 关注页不需要详情页地址。**
- 内嵌模式用 Web Audio 接管 `<video>` 的音频输出：人声版把原声增益降到 0 并同时播放本地 `/api/jobs/<id>/audio` 的纯人声 WAV，原声版把原声增益恢复到 1。同步跟随抖音视频的播放/暂停、拖动、倍速、音量。**全程不写回 `video.muted`**（只有你进入人声模式且抖音当前是静音时，会单向打开声音一次），所以不会再把抖音的静音设置带到下一条视频。
- 如果页面改版导致读不到当前视频 ID，弹窗仍可粘贴分享链接，走独立助手页。
- 目前的内嵌模式**不是实时流式分离**：仍然是先下载整条原视频、本地 GPU 分离、再同步播放。详见下文「能做到“不完整下载就实时处理”吗？」。

批量处理：

- 在**合集页、搜索结果、作者主页、播放列表**等页面上打开扩展弹窗，如果页面里有 2 条以上视频链接，会出现 **「批量 · 本页发现 N 个视频」** 列表。
- 勾选需要的视频（可全选），点 **「处理选中的 N 条」**。扩展会把它们加入本地队列，并打开 `http://127.0.0.1:18765/batch?jobs=…` 批量队列页。
- 队列逐条按顺序处理（同一时间只用 GPU 跑一条），每行显示进度；完成后点 **「查看 / 切换音轨」** 会打开该条的助手结果页，仍可页内切「纯人声版 / 原声版」。
- 一批最多 100 条；单条失败的视频会在队列里标记失败，不影响后面的任务。推荐流的单个正在播放视频仍用「页内处理当前视频」。

> 扩展会用到 `activeTab`、`scripting` 和 localhost / douyin 的 host permission；它**不读取 cookie、不上传音频**。扩展只在 `https://www.douyin.com/*` 上注入按钮。
>
> 浏览器不能自己打开 `file://` 目录，所以「打开文件夹」按钮是通过本地助手调用 Windows Explorer 实现的。

### 手机局域网版（想做 App 内实时替换时最稳的替代）

**先把边界说清：手机上“在抖音 App 里实时过滤音乐”基本做不到。**

- iOS 不允许第三方 App 捕获或替换其他 App 的音频输出；没有系统级音效路由/覆盖层可用，除非越狱或外接硬件。
- Android 10+ 也限制了内部音频捕获（`AudioPlaybackCapture` 需要来源 App 允许，很多媒体 App 会禁止）；就算录到了 PCM，也没有受支持的 API 把处理后的声音“塞回”抖音正在播放的音频里。Root / LSPosed / 外接声卡之类的路子不稳定，不适合日常使用。
- 本机电脑可以当“局域网处理节点”：手机浏览器提交抖音分享链接 → 电脑 GPU 下载+分离 → 手机浏览器看结果。不是 App 内播放，但没有越狱/Root、无需把音频传外网。

使用方法：

1. 手机和电脑连接**同一个 Wi-Fi**（不要访客网络，路由器也不能开 AP 隔离 / 客户端隔离）。
2. 电脑上打开「⚙ 存储与设置」→ 找到 **「手机局域网访问」** 卡片。里面有二维码和带配对码的地址：
   `http://<电脑的局域网 IP>:18766/m?t=<随机配对码>`（地址由网卡自动检测）。
3. 手机扫码，或在手机浏览器输入这个地址。页面里粘贴抖音 App「分享 → 复制链接」得到的链接，点 **「在电脑上处理 · 只留人声」**。
4. 等进度条完成：手机页面里直接播放，支持「纯人声版 / 原声版」切换、可下载 MP4；成品同时自动保存在电脑的 `out\`。

细节：

- 配对码随机生成，保存在 `mobile_token.txt`（已被 git 忽略）；手机版页面/API 只允许**提交任务、读任务结果**，不能改设置或打开电脑文件夹；别把带码链接发到公网、不要在路由器上做端口转发。想换码就删 `mobile_token.txt` 并重启助手。
- 手机端页面由电脑上 18766 端口的独立监听器提供（`http://<电脑IP>:18766`）；桌面本地助手仍是 `127.0.0.1:18765`。
- **如果手机打不开**：电脑的网络可能被 Windows 防火墙拦截。到「Windows 安全中心 → 防火墙和网络保护 → 允许应用通过防火墙」确认 `pythonw.exe` 被允许（专用/当前网络），或管理员运行：
  ```powershell
  netsh advfirewall firewall add rule name="VocalCut LAN" dir=in action=allow protocol=TCP localport=18766 profile=private,public
  ```
  家用 Wi-Fi 若开了「AP 隔离 / 访客隔离」也会互相访问不到；换到主 Wi-Fi 再试。
- 手机版是浏览器 H5 页面（自己的控制条），不是抖音 App 原生播放器；离开同一 Wi-Fi/电脑关机后不能用。

---

## 命令行（本地文件 / 排错）

```bat
vocals.cmd "https://v.douyin.com/xxxx/"
vocals.cmd "https://www.douyin.com/video/7665930064613199114"
vocals.cmd "C:\path\to\video.mp4"
vocals.cmd "链接或文件" --model gpu_rocm
```

- 无参数双击 `vocals.cmd` 会提示粘贴链接或拖入文件。
- 处理完默认用自带的 **mpv** 打开双音轨旁路版：按 `A`（或 `#`）在「AI 人声 / 原始音轨」之间切换，`Q` 退出。
- 不自动播放：`.venv\Scripts\python.exe vocals.py "链接或路径"`。
- `vocals.cmd --help` 查看全部参数。
- 模型参数：

| `--model` | 含义 |
|---|---|
| `gpu_rocm_fast`（默认） | ROCm GPU · Demucs `htdemucs` 极速模式（需 `.venv-rocm`） |
| `gpu_rocm` | ROCm GPU · Demucs `htdemucs_ft` 质量模式（需 `.venv-rocm`） |
| `htdemucs_ft` / `htdemucs` | CPU 排错备用；页面不提供 |

本地输入支持 mp4 / mkv / mov / webm / avi / flv 等视频，以及 wav / mp3 / m4a / flac 等纯音频。纯音频输入只生成 WAV。

---

## 它怎么工作

```
抖音链接 / 分享文本
        │  dydl + dydl_fast.py（8 路 Range 并行，≥8MB）
        ▼
   无水印 MP4（原文件缓存到 downloads\）
        │  ffmpeg  → 44.1kHz 立体声 WAV
        ▼
  ┌───────────────────────┬────────────────────────┐
  │ GPU 极速 (默认)        │ GPU 质量              │
  │ ROCm · htdemucs       │ ROCm · htdemucs_ft    │
  │ .venv-rocm 子进程      │ .venv-rocm 子进程      │
  └───────────┬───────────┴───────────┬────────────┘
              ▼                       ▼
       vocals.wav（人声） + accompaniment.wav（伴奏）
        │
        ├─ ffmpeg 复制视频流 + 人声 AAC → vocals.mp4（网页里播放/下载）
        ├─ ffmpeg 复制视频流 + [AI 人声, 原音轨] → vocals_bypass.mkv（mpv 切换）
        └─ meta.json（标题、模型、耗时、输出清单、缓存来源）
```

- **下载**：开源项目 [`zahT3/dydl`](https://github.com/zahT3/dydl) 解析抖音分享页（不依赖登录，也不走 yt-dlp 的 Douyin extractor；后者当前会被签名墙 403 挡住）。`dydl_fast.py` 保留 dydl 的解析/校验/索引逻辑，在大文件时用 8 个 HTTP Range 连接并行下载，写 `.part` 再合并；失败回退原单连接下载。
- **GPU 环境**：`.venv-rocm\` 是 Windows 原生 **ROCm 7.2.1 + PyTorch 2.9.1**（`torch.cuda` 设备），通过 `rocm_worker.py` 用 Demucs 4.1 跑 `htdemucs` / `htdemucs_ft`（权重来自 `models\huggingface\`，约 400 MB）。GPU 模式只用 ROCm；旧版 ONNX/Kim 路径已停用。
- **CPU 备用**：`vocals.py` 仍保留 Demucs CPU 路径，只用于命令行排错；PyTorch 会使用本机全部逻辑线程（额外 `jobs=2` 片段并行）。
- **播放**：便携版 ffmpeg 9.1 自带 ffprobe；便携版 mpv 0.42 带 Lua 按键脚本 `tools\mpv_toggle_audio.lua`。

### 参考性能

测试机：Ryzen 7 9800X3D（8 核）+ 32 GB RAM + AMD Radeon RX 9070 XT（16 GB 显存），Windows 11，Python 3.12。

| 输入 | 方式 | 分离耗时 | 整流程耗时 |
|---|---|---:|---:|
| 94 秒 / 1080p | **ROCm + htdemucs（默认）** | 9.2 秒（热缓存）；新进程冷启动约 15 秒 | **11.3 秒**（含合成） |
| 94 秒 / 1080p | ROCm + htdemucs_ft | 约 21.8 秒 | — |
| 928 秒 | CPU + htdemucs_ft | — | 约 14 分半 |
| 94 秒 | CPU + htdemucs_ft | — | 约 114 秒 |
| 155 MB 原视频下载 | dydl 单连接 | — | 约 40 秒（某些时段单连接仅 ~0.4 MB/s） |
| 155 MB 原视频下载 | **dydl_fast 8 路 Range** | — | **3.7 秒**（SHA256 与原文件一致） |

> 时间随 GPU、驱动、网络及视频长度变化。GPU 后端只使用 ROCm（AMD 显卡）；`htdemucs` 是默认极速档，`htdemucs_ft` 更慢但质量口径不同。ROCm 首次加载/编译权重会慢几秒。结果卡片会显示每段实际耗时。

### ROCm GPU 环境

本机已经装好的开发者可以跳过这一节；在新机器上需要手动安装（Windows 11 + Python 3.12 + AMD 显卡 + 驱动的版本需满足 AMD 兼容矩阵，ROCm 7.2.1 要求 ≥ 26.2.2；RX 9070 XT 属于 gfx1201）。

1. 按 AMD 文档 <https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/install/installrad/windows/install-pytorch.html> 安装 ROCm 7.2.1 SDK 的 4 个 wheel 和 `torch-2.9.1+rocm7.2.1` / torchaudio / torchvision 的 Windows wheel 到 `.venv-rocm`；
2. 再执行：

```powershell
.venv-rocm\Scripts\python.exe -m pip install demucs==4.1.0 soundfile
.venv-rocm\Scripts\python.exe -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
# 期望：True AMD Radeon RX 9070 XT
```

如果跳过这一步，GPU 模式会提示缺少 `.venv-rocm`；可先在命令行用 CPU 模型 `--model htdemucs_ft`，速度慢很多。

---

## 输出文件与存储

处理成功后默认自动保存到 `out\<名字>\`（URL 输入时目录名是 `douyin_<视频ID>`）：

| 文件 | 内容 |
|---|---|
| `vocals.mp4` | 成品：原视频画面 + AI 人声（AAC 192k）；画面流 `-c:v copy` |
| `vocals_bypass.mkv` | 旁路对比版：默认音轨 = AI 人声；第二音轨 = 原始音频（mpv 按 `A` 切换） |
| `vocals.wav` | 纯人声，44.1 kHz 立体声 16-bit |
| `accompaniment.wav` | 被去掉的配乐/其他声音（`原音频 - 人声`，用于对比，不保证 100% 纯音乐） |
| `meta.json` | 标题、作者、模型、时长、各段耗时、输出清单（也是缓存索引和清理依据） |

- **原视频缓存**：`downloads\`（dydl 索引同步维护）。
- **模型权重**：`models\huggingface\`（Demucs `htdemucs` / `htdemucs_ft`，约 400 MB）。
- **不计入清理、也不会被删除**：`models\`、`tools\`、`.venv*\`、程序文件、你自己的本地源文件。

### 滚动清理（设置页）

页面右上角 **「⚙ 存储与设置」**（或托盘右键「存储与设置…」）打开 <http://127.0.0.1:18765/settings>。

- **最多保留最近的视频**：默认 100 个，`0` = 不限数量。
- **媒体缓存总大小上限**：默认 20480 MB（20 GB），`0` = 不限大小。
- 两项同时生效；每次任务完成、助手启动、保存设置后自动检查，**从最旧的开始删**（整个成品文件夹 + 对应的原视频缓存）。**最新的一个结果始终保留**，即使它本身超过上限。
- 有任务正在处理时，保存设置会先保存，清理会等该任务完成后再执行，不会动正在处理的文件。
- 统计范围：成品 + 原视频下载缓存 + 处理中的临时文件；页面会实时显示各项大小和保留的成品列表。设置保存在项目目录的 `settings.json`（默认值参考 `settings.example.json`）。

### 配置项（`settings.json`）

```json
{
  "max_items": 100,
  "max_total_mb": 20480
}
```

---

## 项目结构

```
vocalcut/
├─ vocals.py            # 核心管线：下载 → 提取 → 分离 → 写 WAV → 合成 MP4/MKV；缓存与 CLI
├─ server.py            # 仅监听 127.0.0.1:18765 的本地 HTTP 服务与 JSON API
├─ storage.py           # 滚动保留设置、统计与清理
├─ tray_app.py          # 系统托盘：静默启动、打开界面、设置、退出
├─ launcher.py          # PyInstaller 打包的桌面启动器源码（生成 DouyinVocals.exe）
├─ rocm_worker.py       # 在 .venv-rocm 子进程中运行的 ROCm Demucs worker
├─ dydl_fast.py         # dydl CLI 包装：大文件 8 路 Range 并行下载 + 回退
├─ web/                 # 本地网页 UI（index / settings / app.js / style.css）
├─ extension/           # Chrome / Edge Manifest V3 扩展（弹窗 + 可选可拖动浮动按钮）
├─ assets/              # 应用图标（app.ico / app.png）
├─ tools/               # make_icon.py、mpv_toggle_audio.lua；ffmpeg/mpv 由 setup 下载（git 忽略）
├─ tests/               # unittest 单元测试（storage / vocals 小工具）
├─ docs/screenshot.png  # README 截图
├─ setup.ps1 / setup.cmd
├─ vocals.cmd           # 命令行入口
├─ requirements.txt     # 主环境依赖锁（Python 3.12 / Windows x64）
├─ settings.example.json
├─ CHANGELOG.md / CONTRIBUTING.md / THIRD_PARTY_NOTICES.md / LICENSE
└─ .github/workflows/ci.yml
```

运行时生成且不入库：`.venv*`、`models/`、`downloads/`、`out/`、`logs/`、`tools/ffmpeg`、`tools/mpv`、`settings.json`、`DouyinVocals.exe`。

---

## 开发

```powershell
# 单元测试（首次安装后）
.venv\Scripts\python.exe -m unittest discover -s tests -v

# 语法检查
.venv\Scripts\python.exe -m py_compile vocals.py server.py storage.py tray_app.py launcher.py rocm_worker.py dydl_fast.py

# 直接启动本地 Web 服务（调试用，控制台模式）
.venv\Scripts\python.exe server.py --no-browser

# 重新打包桌面启动器（一般不需要；setup.ps1 会在缺失时自动构建）
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --noconsole --name DouyinVocals `
  --icon "$PWD\assets\app.ico" --distpath . --workpath build\work --specpath build launcher.py
```

- 重新生成图标：`.venv\Scripts\python.exe tools\make_icon.py`
- 修改 `extension/` 后在 `chrome://extensions/` 点该扩展的刷新按钮，并刷新抖音页。
- `setup.ps1` 必须是 ASCII-only（Windows PowerShell 5.1 兼容），`web/` 与 Python 文件为 UTF-8。

---

## FAQ / 故障排查

**“首次”是什么意思？**
指**某个模型第一次被使用**时联网下载权重，只发生一次：`htdemucs_ft` 约 320 MB、`htdemucs` 约 80 MB。不是每个视频都要下载，也不是用几次 CPU 就会变快。之后决定速度的是模型和硬件；同一视频 + 同一模型再次提交会直接命中缓存。

**CPU 明明是多核，为什么还慢？**
PyTorch 默认用全部逻辑线程；Demucs 的 `jobs=2` 额外片段并行只带来约 13% 提升。CPU 算力和 GPU 不在一个量级上，所以页面只保留 GPU 模式。

**为什么默认用 ROCm，不用 Kim_Vocal_2？**
`Kim_Vocal_2` 是 ONNX 模型，而 Windows 上没有可用的 ROCm ONNX Runtime 后端，无法在 ROCm 上运行。所以 GPU 路径已统一为 ROCm + Demucs：默认 `htdemucs`（极速），可选 `htdemucs_ft`（质量，更重）。旧的 ONNX/Kim 路径已停用并从页面和 CLI 选项移除。

**提示「视频 ID 不完整 / 不是 19 位数字」怎么办？**
抖音视频链接里的 ID 必须是 19 位数字。输入会先经过规范化：自动忽略 `?modeFrom=` 等多余参数、补全协议、接受 `v.douyin.com` 短链 / 分享文本 / `modal_id`；但少一位、截断、图文 `note` 链接会在提交时直接报**链接错误**，不会再启动下载或 GPU，更不会误报成 GPU 失败。回抖音「分享 → 复制链接」重新复制完整链接即可。

**能做到不完整下载就实时处理吗？**

技术上可行，但本版**没有**做真正的流式处理。现在内嵌模式仍然是：识别当前播放的视频 → 后台并行下载整条原视频 → GPU 分离（94 秒视频约 9–15 秒）→ 再切到同步的纯人声音频。

如果一定要“边播边出人声”，大致方案是：

1. 用扩展的 content script + `WebAudio`（`MediaElementSource` / AudioWorklet）或 `chrome.tabCapture` 从当前抖音视频/标签页抓 PCM；
2. 以 10–20 秒窗口（带重叠/交叉淡化）通过本地 WebSocket 发给本机 GPU worker；
3. 把返回的人声块放进队列，与 `<video>` 的 `currentTime` 对齐播放。

它比现在的方案复杂得多：第一段人声也要等一个窗口 + 推理（约 10–20 秒延迟，不是 0 延迟）；分块会损失上下文、在边界可能有音质/残留问题；用户拖进度条到还没处理的位置、倍速、暂停、切到推荐流下一条都要重新调度；还要处理音频捕获的权限与同步漂移。浏览器内直接跑 Demucs 级别的模型（WebGPU/WASM）目前也不现实。所以我们先做了更稳的「**整条快速处理 + 页内无缝切换**」：下载已有 8 路并行、GPU 后整条延迟已经降到了秒到几十秒量级。

**页面按钮「打开成品文件夹」没有反应？**
浏览器本身不能打开 `file://`，这个按钮是由本地助手调用资源管理器。确认托盘助手在运行、浏览器与助手在同一 Windows 用户下。如果仍失败会显示红字提示。

**端口 18765 被占用**
托盘应用会弹窗提示。可能已经开过助手：看右下角托盘里有没有小麦克风，有就双击打开页面。`server.py --port 18767` 可换端口调试，但扩展固定用 18765（手机局域网版单独用 18766）。

**抖音下载失败**
仅支持公开视频的分享链接/页面地址；直播、图文、私密/好友可见、已删除的不支持。接口可能随抖音更新失效，可以尝试更新 dydl：
```bat
.venv\Scripts\python.exe -m pip install -U "git+https://github.com/zahT3/dydl"
```
或者在抖音点「分享 → 复制链接」换一条新链接。

**结果不是 100% 完美**
分离是 AI 估算：说话声通常保留得好；纯音乐残留、丢一点气息、把歌声当人声留下仍可能出现。可切换「GPU 质量」对比；这只是无监督音源分离，不是魔法。

**怎么彻底删除**
退出托盘助手后删除项目目录即可；删除 `out\`、`downloads\`、`logs\`、`settings.json` 只清数据；`models\` 删除后下次会重新下载。桌面快捷方式可用右键删除。

**批量多选没有出现？**
批量列表只扫描当前页面 DOM 里的 `/video/` 链接和可见的 `data-e2e-vid` 元素（合集、搜索、作者主页通常有）；纯推荐流/关注流一般只显示当前一条，所以走页内单条处理。若页面改版后扫描不到，也可以把多条分享链接逐个处理。默认存储上限现在是 **100 个视频 / 20480 MB（20 GB）**，可在存储与设置里修改。

---

## 限制与免责声明

- 仅面向 **Windows 10/11 x64 + Python 3.12**，目前没有 macOS / Linux 支持。
- GPU 仅支持 Windows 11 + AMD ROCm 兼容显卡（ROCm 仅支持 AMD 列出的 RDNA/CDNA 型号，且还要匹配 Windows 驱动）；NVIDIA / Intel 未支持。
- 内嵌/推荐页支持读取抖音页面的 `data-e2e="feed-active-video"` / `data-e2e-vid` 标记；若抖音改版可能失效，此时会退回「用分享链接走独立助手页」。内嵌模式依赖抖音自身播放器与 `<video>` 元素的同步行为，遇到特殊播放器/活动页可能无法启用。
- 抖音下载依赖分享页 / 非官方接口，平台改动可能导致解析失败；请只处理你有权保存、用于个人观看的视频。下载或录制可能受到平台服务条款或当地法律限制，使用风险由你自行承担。
- 本工具不破解 DRM、不绕过登录或付费，不是官方产品；Douyin / ByteDance 商标归其权利人所有。
- 本工具输出内容完全在本机生成；模型和部分算法来自第三方开源项目，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

---

## 致谢

- [Demucs](https://github.com/facebookresearch/demucs) — Meta 的开源音源分离模型
- [dydl](https://github.com/zahT3/dydl) — 抖音分享链解析与下载
- [ffmpeg](https://ffmpeg.org/) · [mpv](https://mpv.io/) · [PyTorch](https://pytorch.org/) · [pystray](https://github.com/moses-palmer/pystray) · [PyInstaller](https://pyinstaller.org/) · [qrcode](https://github.com/lincolnloop/python-qrcode)

## License

[MIT](LICENSE) © 2026 VocalCut contributors · Author: [@pcc-258](https://github.com/pcc-258)
