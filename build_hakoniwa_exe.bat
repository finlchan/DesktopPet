@echo off
REM ---------------------------------------------------------------------------
REM Build the standalone 箱庭島 (Hakoniwa Island) EXE.
REM
REM This is a SEPARATE product from Desktop Pet:
REM - It ships none of Desktop Pet's config, shortcuts, document folders, or pet
REM   images. The only config it writes is hakoniwa_island_config.json beside the
REM   EXE, and it holds the optional server URL / API key only.
REM - It never bundles Desktop Pet's packaging\config.json.
REM
REM Required data that is NOT Python code:
REM - hakoniwa\sql\hakoniwa_sim.sql  — the idle sim source of truth. simdb.py
REM   reads it at <module dir>/sql/hakoniwa_sim.sql, so it must land at
REM   hakoniwa/sql inside the bundle or the frozen EXE raises FileNotFoundError.
REM - hakoniwa\assets — tiles, sprites, ocean background, user-art drop folder.
REM Output folder is ASCII "upload_hakoniwa" so cmd.exe parses this reliably.
REM ---------------------------------------------------------------------------
echo Building HakoniwaIsland...

if not exist "hakoniwa\sql\hakoniwa_sim.sql" (
    echo ERROR: hakoniwa\sql\hakoniwa_sim.sql missing. The idle sim cannot ship without it.
    pause
    exit /b 1
)
if not exist "hakoniwa\sql\advisor_content.sql" (
    echo ERROR: hakoniwa\sql\advisor_content.sql missing. The advisor and achievement pages need it.
    pause
    exit /b 1
)
if not exist "hakoniwa\assets\advisors\serena.png" (
    echo ERROR: hakoniwa\assets\advisors\serena.png missing. The secretary page needs advisor portraits.
    pause
    exit /b 1
)
if not exist "hakoniwa\assets\icons\notify.png" (
    echo ERROR: hakoniwa\assets\icons\notify.png missing. The dock icons need to ship with the EXE.
    pause
    exit /b 1
)
if not exist "hakoniwa\assets\monsters\inora.png" (
    echo ERROR: hakoniwa\assets\monsters\inora.png missing. Tile info needs monster portraits.
    pause
    exit /b 1
)
if not exist "hakoniwa\standalone.py" (
    echo ERROR: hakoniwa\standalone.py missing. That is the standalone entry point.
    pause
    exit /b 1
)

REM Prefer Windows Python launcher, then python / python3 on PATH.
set "PY_CMD="
py -3 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY_CMD=py -3"
if not defined PY_CMD (
    python -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python"
)
if not defined PY_CMD (
    python3 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python3"
)
if not defined PY_CMD (
    echo ERROR: Python not found. Install from https://www.python.org/downloads/
    echo and enable "Add python.exe to PATH", then reopen this terminal.
    pause
    exit /b 1
)
echo Using: %PY_CMD%

REM Icon: prefer an island-specific .ico, else the shared project logo.
set "ISLAND_ICON=logo.ico"
if exist "hakoniwa_island.ico" set "ISLAND_ICON=hakoniwa_island.ico"

REM Only PySide6 is needed. No openpyxl/xlrd, no Desktop Pet hidden imports.
%PY_CMD% -m PyInstaller --noconfirm --onefile --windowed --icon "%ISLAND_ICON%" --add-data "hakoniwa\assets;hakoniwa/assets" --add-data "hakoniwa\sql;hakoniwa/sql" --hidden-import hakoniwa --hidden-import hakoniwa.dialog --hidden-import hakoniwa.view --hidden-import hakoniwa.model --hidden-import hakoniwa.grid --hidden-import hakoniwa.tiles --hidden-import hakoniwa.user_art --hidden-import hakoniwa.save --hidden-import hakoniwa.remote --hidden-import hakoniwa.session --hidden-import hakoniwa.simdb --hidden-import hakoniwa.autonomy --hidden-import hakoniwa.build_tree --collect-submodules hakoniwa --hidden-import pet_chrome --name "HakoniwaIsland" hakoniwa\standalone.py
if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)

REM Rebuild the share folder from scratch so nothing personal can linger.
if exist "upload_hakoniwa" rmdir /s /q "upload_hakoniwa"
mkdir "upload_hakoniwa"

copy /Y "dist\HakoniwaIsland.exe" "upload_hakoniwa\HakoniwaIsland.exe" >nul
if errorlevel 1 (
    echo ERROR: could not copy HakoniwaIsland.exe into upload_hakoniwa.
    pause
    exit /b 1
)

rmdir /s /q build
rmdir /s /q dist
del /q HakoniwaIsland.spec 2>nul

echo.
echo Done. Share this folder: upload_hakoniwa
echo The EXE writes hakoniwa_island_config.json and Data\ beside itself on first run.
pause
