# 箱庭島 standalone acceptance（獨立驗收）

Open the island **without** the full Desktop Pet tray — for checking the AI+Three.js margin ocean.

## Branch

```text
cursor/ocean-gerstner-background-b81d
```

PR: https://github.com/finlchan/DesktopPet/pull/120

## One-click / one-command

From the **repo root** after checking out that branch:

### Windows

Double-click or run:

```bat
run_hakoniwa_island.bat
```

### macOS / Linux

```bash
chmod +x run_hakoniwa_island.sh
./run_hakoniwa_island.sh
```

### Any OS (explicit)

```bash
python -m pip install "PySide6>=6.6" "PySide6-WebEngine>=6.6" openpyxl xlrd
python -m hakoniwa --auto-skill-browser
```

Optional flags:

```bash
python -m hakoniwa --skill-browser          # always open skill HTML in browser
python -m hakoniwa --no-auto-skill-browser  # never open browser
python -m hakoniwa --preset "Storm swell"
```

## What you should see

1. Frameless **箱庭島（未完成）** window with the oblique island map.
2. On-window banner: `live_blit=…` / `webgpu_ok=…` and ocean status.
3. **In-grid 海／淺灘** stay tiled art; living sea is only **outside** the diamond lattice.
4. If Qt WebEngine has WebGPU: animated Three.js ocean-water skill in the margins.
5. If not: PNG margins + the skill page opens in your default browser at  
   `http://127.0.0.1:<port>/index.html?aerial=1&preset=Coastal%20breeze`  
   (Chrome/Edge/Safari with WebGPU for the real look).

## Requirements

- Python 3.10+ recommended  
- GPU/driver that exposes **WebGPU** to Chrome or Qt WebEngine for the living ocean  
- Network once for Three.js CDN modules used by the skill HTML
