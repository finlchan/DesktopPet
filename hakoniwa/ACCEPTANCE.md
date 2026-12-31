# 箱庭島 ocean acceptance

箱庭島 is a **Desktop Pet mini-program**: open it from the running Windows
Desktop Pet app (mini-programs → **箱庭島（未完成）／Hakoniwa (WIP)**). That
integrated window is the **primary** path users run. The standalone launcher
below is only a helper for agents / quick checks without the full tray.

## Branch

```text
cursor/ocean-gerstner-background-b81d
```

PR: https://github.com/finlchan/DesktopPet/pull/120

## Primary: Desktop Pet → 箱庭島

1. Run the packaged / repo Desktop Pet on Windows as usual.
2. Open mini-programs → **箱庭島（未完成）／Hakoniwa (WIP)**.
3. Confirm **outer margins** (outside the operable diamond lattice) **move** —
   living Three.js ocean, not a frozen photoreal PNG.
4. Confirm **in-grid 海／淺灘** stay tiled flat art.
5. Aerial look-down must match the grid (`OBLIQUE_Y≈0.65`), not a shoreline horizon.

### Backend behavior (in that same window)

| Qt WebEngine capability | Margin ocean |
|---|---|
| WebGPU available | wolffe `ocean-water` skill (`index.html`) |
| WebGL only (typical) | Three.js WebGL Gerstner/foam (`webgl-ocean.html`) — **always animates** |
| No WebEngine | Static PNG/wash only |

## Helper: standalone window (optional)

From the **repo root** on this branch (no full tray):

### Windows

```bat
run_hakoniwa_island.bat
```

### Any OS

```bash
python -m pip install "PySide6>=6.6" "PySide6-WebEngine>=6.6" openpyxl xlrd
python -m hakoniwa
```

Optional: `python -m hakoniwa --skill-browser` opens the WebGPU skill HTML in a browser for comparison.
