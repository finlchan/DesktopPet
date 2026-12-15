"""Hourly island clock that does not belong to the 箱庭島 window.

While the hakoniwa server answers, it is the only settler. The pet displays
that island and does not step the same hour again. The local clock catches
up only when the server is down, from the stamp the server last wrote.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from .model import SETTLE_POLL_MS, IslandState, _parse_utc_iso
from .save import load_island, save_island

_SESSIONS: Dict[str, "IslandSession"] = {}


def reconcile_hour(
    local: IslandState,
    server: Optional[IslandState],
    now: Optional[int] = None,
) -> Tuple[IslandState, str, List[str]]:
    """Pick the one settler for this hour.

    A reachable server wins: its snapshot is shown and the local clock does
    not run. If the pet already caught up while the server was down, that
    newer stamp is kept so those hours are not played again. When ``server``
    is None, ``local.settle_due`` applies each missing hour once.
    """
    if server is not None:
        local_stamp = _parse_utc_iso(local.last_settled_at) or 0
        server_stamp = _parse_utc_iso(server.last_settled_at) or 0
        if server_stamp >= local_stamp:
            return server, "server", []
        return local, "local-ahead", []
    notes = local.settle_due(now)
    return local, "offline", notes


class IslandSession(QObject):
    """One save file, one clock. Closing the island window does not stop it."""

    changed = Signal()

    def __init__(self, save_path: Path, parent: QObject | None = None):
        super().__init__(parent)
        self.save_path = Path(save_path)
        loaded = load_island(self.save_path)
        self.state = loaded if loaded is not None else IslandState.new_game()
        self.paused = False
        self.authority = "local"
        self.last_notes: List[str] = []
        self.timer = QTimer(self)
        self.timer.setInterval(SETTLE_POLL_MS)
        self.timer.timeout.connect(lambda: self.tick())
        # Do not settle here. The caller probes the server first.

    def tick(self, now: Optional[int] = None) -> List[str]:
        """Apply every offline hour that is due. No-op while the server is up."""
        if self.paused or self.authority == "server":
            return []
        before = self.state.turn
        notes = self.state.settle_due(now)
        self.last_notes = list(notes)
        if notes or self.state.turn != before:
            self._save()
            self.changed.emit()
        return notes

    def _save(self) -> None:
        try:
            save_island(self.state, self.save_path)
        except OSError:
            pass

    def use_server_snapshot(self, server: IslandState) -> str:
        """Display the server island. Never settle the hour it already played."""
        shown, mode, _notes = reconcile_hour(self.state, server)
        self.authority = "server"
        self.pause()
        self.state = shown
        self.last_notes = []
        self._save()
        self.changed.emit()
        return mode

    def use_offline(self, now: Optional[int] = None) -> List[str]:
        """Server is down. Catch up from the last stamp, once per hour."""
        self.authority = "local"
        self.paused = False
        if not self.timer.isActive():
            self.timer.start()
        return self.tick(now)

    def choose_authority(self, server_url: str = "", api_key: str = "") -> str:
        """Probe the server. Reachable → display only. Down → local catch-up."""
        url = (server_url or "").strip()
        if not url:
            self.use_offline()
            return "offline"
        try:
            from .remote import HakoniwaRemote, HakoniwaRemoteError

            remote = HakoniwaRemote(url, api_key or "")
            remote.health()
            server = remote.get_island()
        except (HakoniwaRemoteError, OSError):
            self.use_offline()
            return "offline"
        return self.use_server_snapshot(server)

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


def island_session(
    save_path: Path,
    server_url: str = "",
    api_key: str = "",
) -> IslandSession:
    """Return the process-wide clock for this save. Creates it on first use.

    The first caller chooses the settler: the server when ``server_url``
    answers, otherwise the local catch-up.
    """
    key = str(Path(save_path).resolve())
    found = _SESSIONS.get(key)
    if found is not None:
        return found
    app = QApplication.instance()
    parent = app if isinstance(app, QObject) else None
    session = IslandSession(key, parent)
    _SESSIONS[key] = session
    session.choose_authority(server_url, api_key)
    return session


def drop_session(save_path: Path) -> None:
    """Forget a clock. Tests use this so temp saves do not leak into the app."""
    key = str(Path(save_path).resolve())
    session = _SESSIONS.pop(key, None)
    if session is not None:
        session.timer.stop()
        session.deleteLater()
