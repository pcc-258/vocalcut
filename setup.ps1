# One-time setup for VocalCut (Windows 10/11 x64, Python 3.12).
# Idempotent: safe to run again. ASCII-only so Windows PowerShell 5.1 reads it correctly.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $Root

function Write-Step([string]$Message) {
    Write-Host "[setup] $Message"
}

$venvPython = Join-Path $Root '.venv\Scripts\python.exe'
$gpuVenvPython = Join-Path $Root '.venv-gpu\Scripts\python.exe'
$ffmpegDir = Join-Path $Root 'tools\ffmpeg\bin'
$mpvDir = Join-Path $Root 'tools\mpv'
$downloadDir = Join-Path $Root 'tools\_download'

# ---------------------------------------------------------------- Python venv
if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Step 'Creating Python virtual environment (.venv)...'
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        throw 'Python was not found in PATH. Install Python 3.12 x64 first (https://www.python.org/downloads/windows/).'
    }
    & $python.Source -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Failed to create .venv' }
}

# ---------------------------------------------------------- Python packages
& $venvPython -c "import torch, demucs, dydl, soundfile, numpy, pystray, PIL" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Step 'Installing Python packages (PyTorch CPU, Demucs, dydl). This downloads a few hundred MB...'
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r (Join-Path $Root 'requirements.txt') --extra-index-url https://download.pytorch.org/whl/cpu
    if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
}
else {
    Write-Step 'Python packages already installed.'
}

# ------------------------------------------------- DirectML GPU environment
if (-not (Test-Path -LiteralPath $gpuVenvPython)) {
    Write-Step 'Creating DirectML GPU virtual environment (.venv-gpu)...'
    $python = Get-Command python -ErrorAction SilentlyContinue
    & $python.Source -m venv .venv-gpu
    if ($LASTEXITCODE -ne 0) { throw 'Failed to create .venv-gpu' }
}
& $gpuVenvPython -c "import torch, torch_directml, audio_separator, onnxruntime, soundfile" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Step 'Installing DirectML GPU packages (audio-separator + onnxruntime-directml). This is a large download...'
    & $gpuVenvPython -m pip install --upgrade pip
    & $gpuVenvPython -m pip install -r (Join-Path $Root 'requirements-directml.txt')
    if ($LASTEXITCODE -ne 0) { throw 'DirectML pip install failed' }
}
else {
    Write-Step 'DirectML GPU packages already installed.'
}

# ------------------------------------------------------------ download helper
New-Item -ItemType Directory -Force -Path $downloadDir | Out-Null
$curl = Get-Command curl.exe -ErrorAction SilentlyContinue
function Get-File([string]$Url, [string]$Destination) {
    if ($curl) {
        & $curl.Source -L --fail --retry 3 --silent --show-error -o $Destination $Url
        if ($LASTEXITCODE -ne 0) { throw "Download failed: $Url" }
    }
    else {
        Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing
    }
}

# ------------------------------------------------------------------- ffmpeg
$ffmpegExe = Join-Path $ffmpegDir 'ffmpeg.exe'
$ffprobeExe = Join-Path $ffmpegDir 'ffprobe.exe'
if (-not (Test-Path -LiteralPath $ffmpegExe) -or -not (Test-Path -LiteralPath $ffprobeExe)) {
    Write-Step 'Downloading ffmpeg (portable, from gyan.dev)...'
    $ffZip = Join-Path $downloadDir 'ffmpeg.zip'
    Get-File 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' $ffZip
    Write-Step 'Extracting ffmpeg...'
    $ffExtract = Join-Path $downloadDir 'ffmpeg'
    if (Test-Path -LiteralPath $ffExtract) { Remove-Item -LiteralPath $ffExtract -Recurse -Force }
    Expand-Archive -LiteralPath $ffZip -DestinationPath $ffExtract -Force
    $bin = Get-ChildItem -LiteralPath $ffExtract -Recurse -Directory -Filter bin | Select-Object -First 1
    if (-not $bin) { throw 'ffmpeg archive had an unexpected layout' }
    New-Item -ItemType Directory -Force -Path $ffmpegDir | Out-Null
    Copy-Item -LiteralPath (Join-Path $bin.FullName 'ffmpeg.exe') -Destination $ffmpegExe -Force
    Copy-Item -LiteralPath (Join-Path $bin.FullName 'ffprobe.exe') -Destination $ffprobeExe -Force
}
else {
    Write-Step 'ffmpeg already installed.'
}

# ---------------------------------------------------------------------- mpv
$mpvExe = Join-Path $mpvDir 'mpv.exe'
if (-not (Test-Path -LiteralPath $mpvExe)) {
    Write-Step 'Resolving the latest portable mpv build...'
    $apiHeaders = @{ 'User-Agent' = 'douyin-vocals-setup' }
    $release = Invoke-RestMethod -Uri 'https://api.github.com/repos/shinchiro/mpv-winbuild-cmake/releases/latest' -Headers $apiHeaders -TimeoutSec 60
    $asset = $release.assets | Where-Object { $_.name -match '^mpv-x86_64-\d{8}-git-.*\.7z$' } | Select-Object -First 1
    if (-not $asset) {
        $asset = $release.assets | Where-Object { $_.name -match '^mpv-x86_64-.*\.7z$' } | Select-Object -First 1
    }
    if (-not $asset) { throw 'Could not find an mpv Windows x64 asset in the latest release' }
    $mpvArchive = Join-Path $downloadDir 'mpv.7z'
    Write-Step "Downloading $($asset.name)..."
    Get-File $asset.browser_download_url $mpvArchive
    Write-Step 'Extracting mpv...'
    New-Item -ItemType Directory -Force -Path $mpvDir | Out-Null
    & tar.exe -xf $mpvArchive -C $mpvDir
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $mpvExe)) {
        throw 'Could not extract mpv archive (tar.exe failed). Try installing 7-Zip or update Windows.'
    }
}
else {
    Write-Step 'mpv already installed.'
}

# ---------------------------------------------------------------- final check
& $ffmpegExe -version | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'ffmpeg check failed' }
if (-not (Test-Path -LiteralPath (Join-Path $mpvDir 'mpv.exe'))) { throw 'mpv check failed' }

# ------------------------------------------------------ desktop launcher exe
$launcherExe = Join-Path $Root 'DouyinVocals.exe'
if (-not (Test-Path -LiteralPath $launcherExe)) {
    Write-Step 'Building the desktop launcher (PyInstaller, no console)...'
    & $venvPython -m PyInstaller --noconfirm --clean --onefile --noconsole --name DouyinVocals `
        --icon (Join-Path $Root 'assets\app.ico') --distpath $Root `
        --workpath (Join-Path $Root 'build\work') --specpath (Join-Path $Root 'build') `
        (Join-Path $Root 'launcher.py')
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $launcherExe)) { throw 'Failed to build DouyinVocals.exe' }
    Remove-Item -LiteralPath (Join-Path $Root 'build') -Recurse -Force -ErrorAction SilentlyContinue
}
else {
    Write-Step 'Desktop launcher already built.'
}

# ---------------------------------------------------------- desktop shortcut
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'assets') | Out-Null
$shortcutLabel = -join ([char[]](0x6296, 0x97F3, 0x7EAF, 0x4EBA, 0x58F0, 0x52A9, 0x624B))
$shortcutPath = Join-Path ([Environment]::GetFolderPath('Desktop')) ($shortcutLabel + '.lnk')
if ((Test-Path -LiteralPath $launcherExe) -and -not (Test-Path -LiteralPath $shortcutPath)) {
    try {
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut($shortcutPath)
        $shortcut.TargetPath = $launcherExe
        $shortcut.WorkingDirectory = $Root
        $shortcut.IconLocation = (Join-Path $Root 'assets\app.ico') + ',0'
        $shortcut.Description = 'VocalCut - local AI vocal isolator for Douyin'
        $shortcut.Save()
        Write-Step 'Desktop shortcut created.'
    }
    catch {
        Write-Host '[setup] Desktop shortcut could not be created (optional).'
    }
}

Remove-Item -LiteralPath $downloadDir -Recurse -Force -ErrorAction SilentlyContinue

Write-Host ''
Write-Host 'Setup complete.'
Write-Host '  1) Double-click DouyinVocals.exe (or the desktop shortcut) -> browser opens http://127.0.0.1:18765/'
Write-Host '  2) Optional: load the "extension" folder at chrome://extensions (Developer mode).'
Write-Host '  3) Or run:  vocals.cmd "https://v.douyin.com/xxxx/"'
Write-Host '  4) Optional ROCm quality backend: see README (manual, about 6 GB).'
Write-Host ''
