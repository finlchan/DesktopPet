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

from .simdb import (
    monster_row,
    monster_rows,
    monster_stomp_amount,
    monster_stomp_effects,
    monster_stomp_scale,
)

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


def stomp_costs(state, target: str, kind: str = "") -> List[Tuple[str, int]]:
    """Every cost one stomp of this target rolls, as (stat, amount).

    ``amount`` is always what the meter actually gives up, so the number in
    the history is the number the reel moved. ``kind`` scales each line by the
    monster's own multiplier from ``monster_stomp_mods``; for ``level`` the
    multiplier changes the chance of losing a level, not the amount (it is all
    or nothing per stomp).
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
        scale = stomp_scale(kind, stat) if kind else 10000
        if scale <= 0:
            continue
        chance = int(row["chance_bp"])
        if stat == "level":
            # The kind's level multiplier widens or narrows the odds.
            chance = chance * scale // 10000
        if chance < 10000 and random.randrange(10000) >= chance:
            continue
        if stat == "level":
            out.append((stat, monster_stomp_amount(row, land, buildings)))
            continue
        current = int(getattr(state, "funds" if stat == "funds" else "food", 0))
        amount = monster_stomp_amount(row, land, buildings, current)
        amount = amount * scale // 10000
        landed = _landed(stat, amount, state)
        if landed <= 0:
            continue
        out.append((stat, landed))
    return out


def apply_stomp_cost(
    state, cell, target: str, kind: str = "", rng: Optional[random.Random] = None
) -> Dict[str, int]:
    """Take the losses for one stomp. Returns what actually landed.

    ``level`` drops the facility one level (never below 0); funds and food are
    subtracted here, so the caller only has to print the result. Every stomp
    lands at least the SQL ``monster_stomp_min_funds``, so no kind can produce
    a free stomp just because its own multipliers are small.
    """
    from .simdb import constant_int

    costs = stomp_costs(state, target, kind)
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
    if not landed:
        floor = max(0, constant_int("monster_stomp_min_funds", 0))
        if floor and int(state.funds) > 0:
            taken = min(floor, int(state.funds))
            state.funds = int(state.funds) - taken
            landed["funds"] = taken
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


# ---------------------------------------------------------------------------
# Monster kinds. Everything a kind does — its name, colour, block glyph, how
# often it walks, how many turns it stays, and how hard it hits each meter —
# comes from the ``monsters`` and ``monster_stomp_mods`` tables. The dict in
# ``model.MONSTERS`` is only the fallback for a tree that cannot read the SQL.
# ---------------------------------------------------------------------------


def kind_row(kind: str):
    """The SQL row for one monster kind, or None when the table has none."""
    try:
        return monster_row(kind)
    except Exception:  # noqa: BLE001 - a missing SQL must not break painting
        return None


def kind_ids() -> List[str]:
    try:
        rows = monster_rows()
    except Exception:  # noqa: BLE001
        return []
    return [str(row["id"]) for row in rows]


def kind_label(kind: str, default: str = "") -> str:
    row = kind_row(kind)
    return str(row["label"]) if row is not None else default


def kind_color(kind: str) -> Optional[Tuple[int, int, int]]:
    row = kind_row(kind)
    if row is None:
        return None
    return (int(row["color_r"]), int(row["color_g"]), int(row["color_b"]))


def kind_glyph(kind: str) -> str:
    row = kind_row(kind)
    return str(row["glyph"] or "square") if row is not None else "square"


def kind_hp(kind: str, default: int = 1) -> int:
    row = kind_row(kind)
    return int(row["hp"]) if row is not None else int(default)


def kind_move_bp(kind: str, default: int = 7500) -> int:
    row = kind_row(kind)
    return int(row["move_bp"]) if row is not None else int(default)


def kind_extra_step_bp(kind: str) -> int:
    row = kind_row(kind)
    if row is None:
        return 0
    try:
        return int(row["extra_step_bp"])
    except (KeyError, IndexError, TypeError, ValueError):
        return 0


def kind_harden_parity(kind: str) -> int:
    row = kind_row(kind)
    if row is None:
        return -1
    try:
        return int(row["harden_parity"])
    except (KeyError, IndexError, TypeError, ValueError):
        return -1


def monster_hardened(kind: str, turn: int) -> bool:
    parity = kind_harden_parity(kind)
    if parity < 0:
        return False
    return int(turn) % 2 == int(parity)


def kind_dwell_turns(kind: str) -> int:
    row = kind_row(kind)
    return int(row["dwell_turns"]) if row is not None else 0


def kind_blurb(kind: str) -> str:
    row = kind_row(kind)
    return str(row["blurb"]) if row is not None else ""


def kind_hits_stat(kind: str, stat: str) -> int:
    """This kind's multiplier (bp) on one loss. 10000 = unchanged."""
    try:
        return monster_stomp_scale(kind, stat)
    except Exception:  # noqa: BLE001
        return 10000


def spawnable_kinds(state) -> List[Tuple[str, int]]:
    """(kind, weight) for every kind whose turn and population gates are met."""
    turn = int(getattr(state, "turn", 1) or 1)
    pop = int(getattr(state, "population", 0) or 0)
    out: List[Tuple[str, int]] = []
    try:
        rows = monster_rows()
    except Exception:  # noqa: BLE001
        return out
    for row in rows:
        weight = int(row["spawn_weight"])
        if weight <= 0:
            continue
        if turn < int(row["min_turn"]) or pop < int(row["min_pop"]):
            continue
        out.append((str(row["id"]), weight))
    return out


def _kind_rng(seed: int, turn: int) -> random.Random:
    """Stable RNG for the kind roll, so a saved island replays the same mix."""
    n = 2166136261
    for ch in f"{int(seed)}:{int(turn)}:monster-kind":
        n = ((n ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return random.Random(n or 1)


def pick_kind(rng: random.Random, state, fallback: str = "inora") -> str:
    """One kind, weighted by ``spawn_weight`` among those already unlocked."""
    candidates = spawnable_kinds(state)
    total = sum(weight for _kind, weight in candidates)
    if total <= 0:
        return fallback
    roll = rng.randrange(total)
    acc = 0
    for kind, weight in candidates:
        acc += weight
        if roll < acc:
            return kind
    return candidates[-1][0]


def stomp_scale(kind: str, stat: str) -> int:
    """Multiplier (bp) this kind applies to one loss line."""
    return kind_hits_stat(kind, stat)
