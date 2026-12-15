"""成就：資料驅動的條件、每回合小加成、以及解鎖的建築。

The four original achievements stay in ``model.ACHIEVEMENTS`` so old saves
keep loading. Everything new comes from ``hakoniwa/sql/advisor_content.sql``:
each row carries its own condition, its one-time 島分數, its per-turn percent
bonus, and (optionally) buildings it unlocks.

The percent bonus is read on the same path as the advisor bonus — ``simdb``
rows turned into integer 資金／糧食 amounts once an hour — so the history line
says where it came from. A row that unlocks a 晚期建築 makes it hand-buildable
instead of only ever appearing from ``spawn_rules``, and can also raise that
building's spawn weight.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from .simdb import (
    achievement_effects,
    achievement_rows,
    achievement_spawn_weight_bp,
    achievement_unlocks,
)

STAT_LABELS = {"funds": "資金", "food": "糧食", "score": "分數"}


def effect_text(achievement_id: str) -> str:
    """「資金 +2%、糧食 +1%」 for one achievement, from its SQL columns."""
    parts: List[str] = []
    for stat, bp in achievement_effects(str(achievement_id)):
        parts.append(f"{STAT_LABELS.get(stat, stat)} +{_percent(bp)}")
    return "、".join(parts)


def sql_achievements() -> List:
    return list(achievement_rows())


def row_of(achievement_id: str) -> Optional[object]:
    for row in achievement_rows():
        if str(row["id"]) == achievement_id:
            return row
    return None


def _compare(value: int, op: str, threshold: int) -> bool:
    op = (op or "").strip().lower()
    if op in ("always", ""):
        return True
    if op == "lt":
        return value < threshold
    if op == "le":
        return value <= threshold
    if op == "gt":
        return value > threshold
    if op == "ge":
        return value >= threshold
    if op == "eq":
        return value == threshold
    return False


def metric_value(state, metric: str, arg: str = "") -> Optional[int]:
    """One condition metric for the island as it stands now."""
    from .advisor import metrics

    if metric == "building":
        return int(state.building_count(arg)) if arg else 0
    values = metrics(state)
    return values.get(metric)


def condition_met(state, row) -> bool:
    metric = str(row["metric"])
    arg = str(row["arg"] or "")
    value = metric_value(state, metric, arg)
    if value is None:
        return False
    return _compare(int(value), str(row["cmp"]), int(row["threshold"]))


def newly_earned(state) -> List[str]:
    """SQL achievements whose condition holds and that this island lacks."""
    have = set(str(key) for key in state.achievements)
    out: List[str] = []
    for row in achievement_rows():
        key = str(row["id"])
        if key in have:
            continue
        if condition_met(state, row):
            out.append(key)
    return out


def earned_bonus_bp(state) -> Dict[str, int]:
    """Per-turn percent bonus from every earned achievement, in basis points."""
    total: Dict[str, int] = {}
    for key in state.achievements:
        for stat, bp in achievement_effects(str(key)):
            total[stat] = total.get(stat, 0) + int(bp)
    return total


def bonus_text(state) -> str:
    """「資金 +3%、糧食 +2%」 for what the island already earned."""
    totals = earned_bonus_bp(state)
    parts = [
        f"{STAT_LABELS[stat]} +{_percent(totals[stat])}"
        for stat in ("funds", "food", "score")
        if totals.get(stat)
    ]
    return "、".join(parts)


def _percent(bp: int) -> str:
    value = f"{bp / 100:.1f}".rstrip("0").rstrip(".")
    return f"{value}%"


def unlock_buildings(achievement_id: str) -> List[str]:
    """Buildings one achievement unlocks (placeable rows only, unique)."""
    seen: List[str] = []
    for row in achievement_unlocks(achievement_id):
        if str(row["kind"]) != "placeable":
            continue
        kind = str(row["building_id"])
        if kind not in seen:
            seen.append(kind)
    return seen


def weighted_buildings(achievement_id: str) -> List[str]:
    """Buildings whose spawn weight this achievement raises."""
    seen: List[str] = []
    for row in achievement_unlocks(achievement_id):
        if str(row["kind"]) != "spawn_weight":
            continue
        kind = str(row["building_id"])
        if kind not in seen:
            seen.append(kind)
    return seen


def is_unlocked_building(state, kind: str) -> bool:
    """True when an earned achievement made ``kind`` hand-buildable."""
    if not kind:
        return False
    for key in state.achievements:
        if kind in unlock_buildings(str(key)):
            return True
    return False


def spawn_weight_bonus_bp(state, kind: str) -> int:
    """Extra spawn weight (basis points) an earned achievement gives a building."""
    earned: Sequence[str] = [str(key) for key in state.achievements]
    return achievement_spawn_weight_bp(kind, earned)


def label_of(kind: str) -> str:
    from .model import BUILDINGS

    return str(BUILDINGS.get(kind, {}).get("label") or kind)
