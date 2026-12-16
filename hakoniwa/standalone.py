"""箱庭島 standalone window — its own EXE, no Desktop Pet.

Why this exists: the island is its own program. Desktop Pet must not carry the
island's files, and the island must not read or write Desktop Pet's
``config.json`` or save data. This module wires the island window to a
dedicated config file that holds only the optional server URL and API key.

Run from source: ``python hakoniwa_standalone.py``
Frozen build: ``build_hakoniwa_exe.bat`` (or the build-hakoniwa-standalone
workflow) produces ``HakoniwaIsland.exe``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

from PySide6.QtCore import QLockFile
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

APP_NAME = "箱庭島 Hakoniwa Island"
WINDOW_TITLE = "箱庭島／Hakoniwa Island"
# Standalone release version (YYMMDD.NN). Not Desktop Pet's APP_VERSION.
ISLAND_VERSION = "261216.01"
CONFIG_NAME = "hakoniwa_island_config.json"

# Only these keys belong to the island. Nothing from Desktop Pet is read.
DEFAULT_CONFIG: Dict[str, Any] = {
    "hakoniwa": {
        "server_url": "",
        "api_key": "",
    },
}


def app_dir() -> Path:
    """Folder beside the EXE (frozen) or this source file (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    """Folder holding bundled read-only resources."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent.parent


class IslandConfig:
    """Small config manager for the island alone.

    Mirrors the ``get``/``set``/``config_path`` shape the island dialog expects,
    but the file lives beside the standalone EXE and holds server connection
    settings only — no pet, shortcut, or document settings.
    """

    def __init__(self, config_path: Path):
        self.config_path = Path(config_path)
        self.config: Dict[str, Any] = json.loads(json.dumps(DEFAULT_CONFIG))
        self.load()

    def load(self) -> None:
        if not self.config_path.exists():
            # Write the default file on first run so it is there to edit, and so
            # the folder layout matches what the release notes promise.
            self.save()
            return
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
        except Exception as exc:
            print(f"Failed to load island config, using defaults: {exc}")
            return
        if isinstance(loaded, dict) and isinstance(loaded.get("hakoniwa"), dict):
            server = loaded["hakoniwa"]
            for key in ("server_url", "api_key"):
                if key in server:
                    self.config["hakoniwa"][key] = str(server[key] or "")

    def save(self) -> None:
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            print(f"Failed to save island config: {exc}")

    def get(self, *keys: str) -> Any:
        value: Any = self.config
        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return None
        return value

    def set(self, keys: List[str], value: Any, save: bool = True) -> None:
        target = self.config
        for key in keys[:-1]:
            if key not in target or not isinstance(target[key], dict):
                target[key] = {}
            target = target[key]
        target[keys[-1]] = value
        if save:
            self.save()


def load_app_icon() -> QIcon:
    """Prefer an island-named icon, then the shared project logo."""
    for candidate in (
        resource_dir() / "hakoniwa_island.ico",
        resource_dir() / "logo.ico",
        resource_dir() / "logo.png",
    ):
        if candidate.exists():
            return QIcon(str(candidate))
    return QIcon()


def acquire_single_instance() -> QLockFile | None:
    """One island process per machine, so hourly settles do not double up."""
    lock_path = Path(sys.executable if getattr(sys, "frozen", False) else __file__)
    lock = QLockFile(str(lock_path.parent / "HakoniwaIsland.lock"))
    if not lock.tryLock(100):
        return None
    return lock


def run_selftest(report_path: Path | None = None) -> int:
    """Prove the frozen EXE can load its bundled SQL and take a real turn.

    A windowed EXE has no console on Windows, so the result goes to a file and
    the exit code carries pass/fail. CI runs the built EXE with ``--selftest``
    before publishing, which catches a missing ``hakoniwa/sql`` for real.
    """
    import random

    lines: List[str] = []

    def note(text: str) -> None:
        # A windowed EXE often has no stdout (sys.stdout is None), so printing
        # must never be the thing that fails the check.
        lines.append(text)
        try:
            print(text)
        except Exception:
            pass

    try:
        from hakoniwa import simdb
        from hakoniwa.autonomy import run_autonomous_turn
        from hakoniwa.model import IslandState

        note(f"frozen={getattr(sys, 'frozen', False)}")
        note(f"sql_path={simdb.SQL_PATH}")
        if not simdb.SQL_PATH.is_file():
            note("FAIL missing idle sim SQL")
            return 2
        con = simdb.connect()
        for table in (
            "axes",
            "policies",
            "spawn_rules",
            "disasters",
            "monster_stomp_effects",
            "monsters",
            "seasons",
        ):
            count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            note(f"{table}={count}")
            if count <= 0:
                note(f"FAIL empty table {table}")
                return 3
        # The advisor／achievement content lives in its own SQL file. If a build
        # ships only hakoniwa_sim.sql, these tables are missing and the island
        # pages would come up empty, so this check belongs with the EXE test.
        for table in ("advisors", "advisor_advice", "achievements", "advisor_levels", "advisor_events"):
            try:
                count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except Exception:
                note(f"FAIL missing table {table} ({simdb.ADVISOR_SQL_REPO_PATH})")
                return 6
            note(f"{table}={count}")
            if count <= 0:
                note(f"FAIL empty table {table}")
                return 6

        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 4242
        if state.cycle_direction("econ_01") != "ok":
            note("FAIL could not set primary policy")
            return 4
        notes = run_autonomous_turn(state)
        note(f"turn_notes={notes}")
        if not notes:
            note("FAIL the idle turn produced no log line")
            return 5
        note("RESULT=OK")
        return 0
    except Exception as exc:  # noqa: BLE001 - report anything the EXE hits
        note(f"FAIL {type(exc).__name__}: {exc}")
        return 1
    finally:
        if report_path is not None:
            try:
                report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            except Exception:
                pass


def selftest_report_path() -> Path:
    """Report beside the EXE, named after it."""
    stem = Path(sys.executable).stem if getattr(sys, "frozen", False) else "HakoniwaIsland"
    return app_dir() / f"{stem}.selftest.txt"


def main(argv: List[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)

    if "--selftest" in argv:
        return run_selftest(selftest_report_path())

    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(ISLAND_VERSION)
    app.setWindowIcon(load_app_icon())
    font = QFont("Microsoft JhengHei", 9)
    app.setFont(font)

    instance_lock = acquire_single_instance()
    if instance_lock is None:
        QMessageBox.information(
            None, APP_NAME, "箱庭島 is already running.\n箱庭島 已經在執行中。"
        )
        return 0
    app._instance_lock = instance_lock

    cfg = IslandConfig(app_dir() / CONFIG_NAME)

    from hakoniwa.dialog import HakoniwaIslandDialog

    dialog = HakoniwaIslandDialog(cfg, None, title=WINDOW_TITLE)
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
