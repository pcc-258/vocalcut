@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
title Douyin Vocals Helper

if not exist ".venv\Scripts\python.exe" goto :need_setup
if not exist "tools\ffmpeg\bin\ffmpeg.exe" goto :need_setup
if not exist "tools\mpv\mpv.exe" goto :need_setup
goto :run

:need_setup
echo.
echo First run: installing the local helper (one time)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
if errorlevel 1 (
  echo Setup failed. Read the message above.
  pause
  exit /b 1
)

:run
".venv\Scripts\python.exe" "%~dp0vocals.py" --play %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo Process failed. Read the message above.
  pause
)
exit /b %RC%
