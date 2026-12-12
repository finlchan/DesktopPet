@echo off
REM One-click Hakoniwa island (箱庭島) for ocean acceptance.
REM Run from the DesktopPet repo root (this PR branch).
setlocal
cd /d "%~dp0"

set "PY_CMD="
py -3 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY_CMD=py -3"
if not defined PY_CMD (
    python -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python"
)
if not defined PY_CMD (
    echo ERROR: Python 3 not found. Install from https://www.python.org/downloads/
    echo and enable "Add python.exe to PATH".
    pause
    exit /b 1
)

echo Using: %PY_CMD%
echo Installing/checking PySide6 + WebEngine (first run may take a minute)...
%PY_CMD% -m pip install -q "PySide6>=6.6" "PySide6-WebEngine>=6.6" openpyxl xlrd
if errorlevel 1 (
    echo pip install failed.
    pause
    exit /b 1
)

REM Help Chromium expose WebGPU when the GPU supports it.
set "QTWEBENGINE_CHROMIUM_FLAGS=--enable-unsafe-webgpu --enable-features=Vulkan,WebGPU --ignore-gpu-blocklist"

echo.
echo Opening 箱庭島 standalone...
echo   - Living ocean needs WebGPU in Qt WebEngine or Chrome.
echo   - If WebGPU is missing, margins stay on PNG and the skill page opens in your browser.
echo.
%PY_CMD% -m hakoniwa --auto-skill-browser
set "EC=%ERRORLEVEL%"
if not "%EC%"=="0" (
    echo Exit code %EC%
    pause
)
exit /b %EC%
