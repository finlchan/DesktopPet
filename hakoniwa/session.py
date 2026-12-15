"""Hourly island clock that does not belong to the 箱庭島 window.

The window can be open or closed. This object stays on the application,
settles the save when an hour is due, and tells any open window to repaint.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from .model import SETTLE_POLL_MS, IslandState
from .save import load_island, save_island

_SESSIONS: Dict[str, "IslandSession"] = {}


class IslandSession(QObject):
    """One save file, one clock. Closing the island window does not stop it."""

    changed = Signal()

    def __init__(self, save_path: Path, parent: QObject | None = None):
        super().__init__(parent)
        self.save_path = Path(save_path)
        loaded = load_island(self.save_path)
        self.state = loaded if loaded is not None else IslandState.new_game()
        self.paused = False
        self.last_notes: List[str] = []
        self.timer = QTimer(self)
        self.timer.setInterval(SETTLE_POLL_MS)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        # Catch up hours that passed while the whole app was shut.
        self.tick()

    def tick(self) -> List[str]:
        """Apply every hour that is due. No-op while a server is the clock."""
        if self.paused:
            return []
        before = self.state.turn
        notes = self.state.settle_due()
        self.last_notes = list(notes)
        if notes or self.state.turn != before:
            try:
                save_island(self.state, self.save_path)
            except OSError:
                pass
            self.changed.emit()
        return notes

    def consume_notes(self) -> List[str]:
        notes = list(self.last_notes)
        self.last_notes = []
        return notes

    def adopt(self, state: IslandState) -> None:
        """Point the clock at another island object (server snapshot or new game)."""
        self.state = state

    def pause(self) -> None:
        """Server connection is settling. Don't also step the local file."""
        self.paused = True
        self.timer.stop()

    def resume(self) -> None:
        """Local play. The clock keeps going even if the window is hidden."""
        self.paused = False
        if not self.timer.isActive():
            self.timer.start()


def island_session(save_path: Path) -> IslandSession:
    """Return the process-wide clock for this save. Creates it on first use."""
    key = str(Path(save_path).resolve())
    found = _SESSIONS.get(key)
    if found is not None:
        return found
    app = QApplication.instance()
    parent = app if isinstance(app, QObject) else None
    session = IslandSession(key, parent)
    _SESSIONS[key] = session
    return session


def drop_session(save_path: Path) -> None:
    """Forget a clock. Tests use this so temp saves do not leak into the app."""
    key = str(Path(save_path).resolve())
    session = _SESSIONS.pop(key, None)
    if session is not None:
        session.timer.stop()
        session.deleteLater()
