"""Bundled HUD art: advisor portraits, dock icons, and monster portraits.

Portraits live in ``hakoniwa/assets/advisors/{id}.png``.
Dock icons live in ``hakoniwa/assets/icons/{kind}.png``.
Monster portraits live in ``hakoniwa/assets/monsters/{kind}.png``.
The map keeps the existing color-block glyphs so kinds stay distinct
in a small oblique cell; 方格資訊 shows the portrait.
All of these folders ship with the standalone EXE because the build
already adds the whole ``hakoniwa/assets`` tree.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtGui import QPixmap

ADVISOR_IDS = ("serena", "mira", "shione", "akari", "gan")
ICON_FILES = ("notify", "build", "info", "guestbook", "settings")
MONSTER_IDS = ("inora", "gleaner", "wrecker", "loiterer")

_PORTRAIT_CACHE: Dict[str, Optional[QPixmap]] = {}
_ICON_CACHE: Dict[str, Optional[QPixmap]] = {}
_MONSTER_CACHE: Dict[str, Optional[QPixmap]] = {}


def assets_dir() -> Path:
    """Package assets, including the frozen onefile extract dir."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "hakoniwa" / "assets"
        if bundled.is_dir():
            return bundled
    return Path(__file__).resolve().parent / "assets"


def advisor_portrait_path(advisor_id: str) -> Path:
    return assets_dir() / "advisors" / f"{advisor_id}.png"


def icon_path(kind: str) -> Path:
    return assets_dir() / "icons" / f"{kind}.png"


def monster_portrait_path(kind: str) -> Path:
    return assets_dir() / "monsters" / f"{kind}.png"


def _load(path: Path) -> Optional[QPixmap]:
    if not path.is_file():
        return None
    pix = QPixmap(str(path))
    if pix.isNull():
        return None
    return pix


def advisor_portrait(advisor_id: str) -> Optional[QPixmap]:
    key = str(advisor_id or "")
    if key not in _PORTRAIT_CACHE:
        _PORTRAIT_CACHE[key] = _load(advisor_portrait_path(key)) if key else None
    return _PORTRAIT_CACHE[key]


def hud_icon(kind: str) -> Optional[QPixmap]:
    key = str(kind or "")
    if key not in _ICON_CACHE:
        _ICON_CACHE[key] = _load(icon_path(key)) if key else None
    return _ICON_CACHE[key]


def monster_portrait(kind: str) -> Optional[QPixmap]:
    key = str(kind or "")
    if key not in _MONSTER_CACHE:
        _MONSTER_CACHE[key] = _load(monster_portrait_path(key)) if key else None
    return _MONSTER_CACHE[key]


def bundled_advisor_portraits_present() -> bool:
    return all(advisor_portrait_path(aid).is_file() for aid in ADVISOR_IDS)


def bundled_hud_icons_present() -> bool:
    return all(icon_path(kind).is_file() for kind in ICON_FILES)


def bundled_monster_portraits_present() -> bool:
    return all(monster_portrait_path(kind).is_file() for kind in MONSTER_IDS)
