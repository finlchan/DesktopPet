#!/usr/bin/env bash
# One-command Hakoniwa island (箱庭島) for ocean acceptance.
# Run from the DesktopPet repo root (this PR branch).
set -euo pipefail
cd "$(dirname "$0")"

PY=python3
if ! command -v "$PY" >/dev/null 2>&1; then
  PY=python
fi
echo "Using: $PY"

echo "Installing/checking PySide6 + WebEngine..."
"$PY" -m pip install -q 'PySide6>=6.6' 'PySide6-WebEngine>=6.6' openpyxl xlrd

export QTWEBENGINE_CHROMIUM_FLAGS="${QTWEBENGINE_CHROMIUM_FLAGS:---enable-unsafe-webgpu --enable-features=Vulkan,WebGPU --ignore-gpu-blocklist}"

echo
echo "Opening 箱庭島 standalone..."
echo "  Living margin ocean: WebGPU skill when available, else Three.js WebGL fallback."
exec "$PY" -m hakoniwa
