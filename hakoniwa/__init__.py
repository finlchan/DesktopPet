"""箱庭島 — Desktop Pet mini-program (箱庭斜視 + simplified v1 loop).

Public entry: HakoniwaIslandDialog (lazy-imported from .dialog).
Optional NAS client: hakoniwa.remote.HakoniwaRemote.

View checklist (mandatory after any map/view change):
  1. Player view cell height equals twice the solar-farm left–right-to-bottom
     distance after the left and right tips match cell width.
  2. ``hakoniwa.grid.OBLIQUE_Y_SCALE`` matches that ratio.
  3. Run ``python -m hakoniwa.smoke_test`` (asserts projection invariant).
  4. Tiles stay flat: no under-tile thickness and no side walls.
"""

from .model import IslandState, BUILDINGS, TERRAIN

__all__ = [
    "IslandState",
    "BUILDINGS",
    "TERRAIN",
    "HakoniwaIslandDialog",
]


def __getattr__(name):
    if name == "HakoniwaIslandDialog":
        from .dialog import HakoniwaIslandDialog

        return HakoniwaIslandDialog
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
