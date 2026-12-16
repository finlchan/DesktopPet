"""What a monster's stomp costs the island, entirely from SQL.

``monster_stomp_effects`` says how much one stomp takes. Each row names a
target (a facility the direction placed, a hand-built building, bare land, a
monument that cannot be knocked down, or a stomp a defense facility blocked)
and one stat: funds, food, or a facility level. The amount is written for the
starting seven cells and grows with both the island's size and how built-up it
is, with a floor so a small island still loses something and a cap so one
stomp can never empty a meter.

A stomp that the tables make free would be a stomp the monster did not need to
be on the map for, so every target carries at least one guaranteed row.
"""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

from .simdb import monster_stomp_amount, monster_stomp_effects

# Where the monster's foot came down. Each maps to rows in the table.
TARGET_FACILITY = "facility"
TARGET_PLAIN = "plain"
TARGET_LAND = "land"
TARGET_MONUMENT = "monument"
TARGET_SAVED = "saved"

STAT_LABELS = {"funds": "資金", "food": "糧食", "level": "設施等級"}


def target_for_cell(cell, policy_spawn: bool, monument: bool) -> str:
    """Which table target this cell is, in priority order."""
    if monument:
        return TARGET_MONUMENT
    if policy_spawn:
        return TARGET_FACILITY
    if getattr(cell, "building", None):
        return TARGET_PLAIN
    return TARGET_LAND


def _landed(stat: str, amount: int, state) -> int:
    """How much of ``amount`` the meter can actually take (never below 0)."""
    if amount <= 0:
        return 0
    current = int(getattr(state, "funds" if stat == "funds" else "food", 0))
    return min(amount, max(0, current))


def stomp_costs(state, target: str) -> List[Tuple[str, int]]:
    """Every cost one stomp of this target rolls, as (stat, amount).

    ``amount`` is always what the meter actually gives up, so the number in
    the history is the number the reel moved.
    """
    land = int(state.land_count())
    buildings = sum(1 for row in state.cells for cell in row if cell.building)
    out: List[Tuple[str, int]] = []
    for row in monster_stomp_effects():
        if str(row["target"]) != target:
            continue
        stat = str(row["stat"])
        if stat not in ("funds", "food", "level"):
            continue
        chance = int(row["chance_bp"])
        if chance < 10000 and random.randrange(10000) >= chance:
            continue
        if stat == "level":
            out.append((stat, monster_stomp_amount(row, land, buildings)))
            continue
        current = int(getattr(state, "funds" if stat == "funds" else "food", 0))
        amount = monster_stomp_amount(row, land, buildings, current)
        landed = _landed(stat, amount, state)
        if landed <= 0:
            continue
        out.append((stat, landed))
    return out


def apply_stomp_cost(state, cell, target: str, rng: Optional[random.Random] = None) -> Dict[str, int]:
    """Take the losses for one stomp. Returns what actually landed.

    ``level`` drops the facility one level (never below 0); funds and food are
    subtracted here, so the caller only has to print the result.
    """
    costs = stomp_costs(state, target)
    landed: Dict[str, int] = {}
    for stat, amount in costs:
        if stat == "level":
            level = int(getattr(cell, "level", 0) or 0)
            if level <= 0:
                continue
            taken = min(level, max(1, amount))
            cell.level = level - taken
            landed["level"] = landed.get("level", 0) + taken
            continue
        available = int(getattr(state, "funds" if stat == "funds" else "food", 0))
        taken = min(amount, max(0, available))
        if taken <= 0:
            continue
        if stat == "funds":
            state.funds = available - taken
        else:
            state.food = available - taken
        landed[stat] = landed.get(stat, 0) + taken
    return landed


def cost_text(landed: Dict[str, int]) -> str:
    """`資金 -34、糧食 -12、設施等級 -1`, or '' when nothing landed."""
    parts: List[str] = []
    for stat in ("funds", "food"):
        value = int(landed.get(stat, 0))
        if value:
            parts.append(f"{STAT_LABELS[stat]} -{value}")
    level = int(landed.get("level", 0))
    if level:
        parts.append(f"{STAT_LABELS['level']} -{level}")
    return "、".join(parts)
