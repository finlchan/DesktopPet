"""One idle turn: two chosen policies, maybe a building, maybe a disaster.

Numbers, exclusions, spawn rules, and disaster odds come from
``hakoniwa/sql/hakoniwa_sim.sql`` via ``simdb``. The roll uses the island
``sim_seed`` and the current turn, not the process-wide ``random`` stream,
so a saved island replays the same autonomous result.
"""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .simdb import (
    BASELINE_LAND,
    axis_bonus,
    building_axis_effects,
    constant_int,
    disaster_effects,
    disaster_effects_for,
    disaster_mitigations,
    disaster_mods,
    disaster_visual,
    disasters,
    effects,
    exclusion_reason,
    policy_bonus,
    policy_row,
    spawn_rules,
)
from .season import (
    change_note as season_change_note,
    disaster_chance_delta as season_delta,
    disaster_weight_delta as season_disaster_weight,
)

STATS = ("funds", "food", "people", "military")
# Upper bound on self-reclaimed land so a long run cannot fill the whole grid.
LAND_RECLAIM_MAX = 60
STAT_LABELS = {
    "funds": "資金",
    "food": "糧食",
    "people": "人口",
    "military": "軍備",
}


def turn_rng(seed: int, turn: int, tag: str) -> random.Random:
    """Stable RNG for one named roll. Independent of ``random.seed``."""
    n = 2166136261
    for ch in f"{int(seed)}:{int(turn)}:{tag}":
        n = ((n ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return random.Random(n or 1)


def scale_amount(amount: int, percent: int) -> int:
    """Apply an integer percent. 100 leaves the amount unchanged.

    Halves round away from zero, so a secondary ``+1`` still moves the island
    instead of vanishing.
    """
    amount = int(amount)
    percent = int(percent)
    if amount == 0 or percent <= 0:
        return 0
    if percent >= 100:
        return amount
    sign = 1 if amount > 0 else -1
    scaled = (abs(amount) * percent + 50) // 100
    return sign * scaled


def _add(total: Dict[str, int], rows: Sequence[Tuple[str, int]], percent: int) -> None:
    for stat, amount in rows:
        if stat not in total:
            continue
        total[stat] += scale_amount(int(amount), percent)


def _active_pair(state) -> Tuple[str, str]:
    primary = str(getattr(state, "direction_primary", "") or "").strip()
    secondary = str(getattr(state, "direction_secondary", "") or "").strip()
    if not primary or policy_row(primary) is None:
        return "", ""
    if (
        not secondary
        or secondary == primary
        or policy_row(secondary) is None
        or exclusion_reason(primary, secondary)
    ):
        secondary = ""
    return primary, secondary


def direction_deltas(state) -> Dict[str, int]:
    """Funds / food / people / military from the two selected policies only."""
    total = {stat: 0 for stat in STATS}
    primary, secondary = _active_pair(state)
    if not primary:
        return total
    _add(total, effects(primary), 100)
    if not secondary:
        return total
    percent = constant_int("secondary_percent", 50)
    _add(total, effects(secondary), percent)
    primary_axis = str(policy_row(primary)["axis_id"])
    secondary_axis = str(policy_row(secondary)["axis_id"])
    if primary_axis != secondary_axis:
        _add(total, axis_bonus(primary_axis, secondary_axis), 100)
    _add(total, policy_bonus(primary, secondary), 100)
    return total


def _selected_axes(state) -> Set[str]:
    primary, secondary = _active_pair(state)
    axes: Set[str] = set()
    if primary:
        axes.add(str(policy_row(primary)["axis_id"]))
    if secondary:
        axes.add(str(policy_row(secondary)["axis_id"]))
    return axes


def _first_cell(state, kind: str) -> Optional[Tuple[int, int]]:
    for i in range(state.size):
        for j in range(state.size):
            if state.cell(i, j).mark:
                continue
            if state.can_place_building(i, j, kind, for_spawn=True):
                return i, j
    return None


def _reclaim_land(state) -> str:
    """Buy one coastal plot when nothing is free for a rule that wants space.

    The island grows itself instead of stalling once the starting seven
    cells fill up. Returns the reclaimed cell note, or ''.
    """
    if state.land_count() >= LAND_RECLAIM_MAX:
        return ""
    from .model import Cell

    cost = constant_int("land_reclaim_funds", 0)
    spendable = state.spendable_funds() if hasattr(state, "spendable_funds") else int(state.funds)
    if cost <= 0 or spendable < cost:
        return ""
    # Shallow first (cheapest step), then sea; both must touch land. Keep a
    # shallow ring so the island never loses its 淺灘 coast entirely.
    keep_shallow = constant_int("keep_shallow_min", 6)
    for terrain in ("shallow", "sea"):
        if terrain == "shallow" and state.terrain_count("shallow") <= keep_shallow:
            continue
        for i in range(state.size):
            for j in range(state.size):
                cell = state.cell(i, j)
                if cell.terrain != terrain or cell.building:
                    continue
                if not state._adjacent_to_land(i, j):
                    continue
                state.funds = int(state.funds) - cost
                state.cells[i][j] = Cell("grass")
                return f"填海造陸 −{cost} 資金 ({i},{j})"
    return ""


def _cross_axis_bonus(state, target_axis: str, kind: str) -> int:
    """Bonus the *other* selected axis's buildings push onto ``target_axis``.

    Only buildings the primary axis placed count, and only when the target is
    the secondary axis. Everything comes from ``building_axis_effects``.
    """
    primary, secondary = _active_pair(state)
    if not primary or not secondary:
        return 0
    if str(policy_row(secondary)["axis_id"]) != target_axis:
        return 0
    primary_axis = str(policy_row(primary)["axis_id"])
    total = 0
    for row in state.cells:
        for cell in row:
            if not cell.building or cell.spawn_axis != primary_axis:
                continue
            for effect in building_axis_effects(cell.building):
                if str(effect["kind"]) != kind:
                    continue
                if str(effect["target_axis"]) != target_axis:
                    continue
                total += int(effect["amount_bp"])
    return total


def _eligible_rules(
    state, axes: Set[str], require_space: bool = True, affordable: bool = True
) -> List:
    from .simdb import building_build_cost

    found = []
    for rule in spawn_rules():
        if str(rule["axis_id"]) not in axes:
            continue
        if int(state.turn) < int(rule["min_turn"]):
            continue
        if int(state.population) < int(rule["min_pop"]):
            continue
        if int(state.funds) < int(rule["min_funds"]):
            continue
        if state.land_count() < int(rule["min_land"]):
            continue
        kind = str(rule["building_id"])
        if state.building_count(kind) >= int(rule["max_count"]):
            continue
        requires = str(rule["requires_building"] or "")
        if requires and state.building_count(requires) <= 0:
            continue
        if int(rule["weight"]) <= 0:
            continue
        spendable = state.spendable_funds() if hasattr(state, "spendable_funds") else int(state.funds)
        if affordable and building_build_cost(kind, state.land_count()) > spendable:
            # Too expensive this hour. Skip it so a cheaper building can go
            # up instead of the hour being wasted.
            continue
        if require_space and _first_cell(state, kind) is None:
            continue
        found.append(rule)
    return found


def _rule_weight(state, rule) -> int:
    """SQL weight plus what the primary axis's buildings and earned achievements add."""
    base = int(rule["weight"])
    axis = str(rule["axis_id"])
    bonus_bp = _cross_axis_bonus(state, axis, "spawn")
    from .achievements import spawn_weight_bonus_bp

    bonus_bp += spawn_weight_bonus_bp(state, str(rule["building_id"]))
    if not bonus_bp:
        return max(0, base)
    return max(0, base + base * bonus_bp // 10000)


def _weighted_pick(rng: random.Random, rules: Sequence, weights: Sequence[int]):
    total = sum(weights)
    if total <= 0:
        return None
    roll = rng.randrange(total)
    acc = 0
    for rule, weight in zip(rules, weights):
        acc += weight
        if roll < acc:
            return rule
    return rules[-1]


def cross_axis_summary(state) -> List[str]:
    """Readable lines for the 方針 page: what the primary axis is pushing.

    Derived from cells the primary axis spawned and ``building_axis_effects``,
    so the lines disappear when those buildings are gone.
    """
    from .model import BUILDINGS
    from .simdb import axes

    primary, secondary = _active_pair(state)
    if not primary or not secondary:
        return []
    primary_axis = str(policy_row(primary)["axis_id"])
    secondary_axis = str(policy_row(secondary)["axis_id"])
    labels = {str(row["id"]): str(row["label"]) for row in axes()}
    spawn_names: List[str] = []
    disaster_names: List[str] = []
    disaster_amount = 0
    for row in state.cells:
        for cell in row:
            if not cell.building or cell.spawn_axis != primary_axis:
                continue
            name = str(
                BUILDINGS.get(cell.building, {}).get("label") or cell.building
            )
            for effect in building_axis_effects(cell.building):
                if str(effect["target_axis"]) != secondary_axis:
                    continue
                if str(effect["kind"]) == "spawn":
                    if name not in spawn_names:
                        spawn_names.append(name)
                elif str(effect["kind"]) == "disaster":
                    disaster_amount += int(effect["amount_bp"])
                    if name not in disaster_names:
                        disaster_names.append(name)
    target = labels.get(secondary_axis, secondary_axis)
    lines: List[str] = []
    for name in spawn_names:
        lines.append(f"{name} 推動{target}軸：{target}的建築更容易長出來")
    if disaster_names and disaster_amount:
        direction = "更容易發生" if disaster_amount > 0 else "比較不容易發生"
        lines.append(
            f"{'／'.join(disaster_names)} 讓{target}軸的災害{direction}"
        )
    return lines


def _future_rules(state, axes: Set[str]) -> List:
    """Rules still out of reach only because no plot is free yet.

    They are close: turn, population, prerequisite, and count all pass, but
    the island has no room. Seeing one is the signal to grow the island.
    """
    found = []
    for rule in spawn_rules():
        if str(rule["axis_id"]) not in axes:
            continue
        if int(state.turn) < int(rule["min_turn"]):
            continue
        if int(state.population) < int(rule["min_pop"]):
            continue
        kind = str(rule["building_id"])
        if state.building_count(kind) >= int(rule["max_count"]):
            continue
        requires = str(rule["requires_building"] or "")
        if requires and state.building_count(requires) <= 0:
            continue
        if int(rule["weight"]) <= 0:
            continue
        found.append(rule)
    return found


def _try_spawn(state) -> Tuple[str, str]:
    """Place at most one building. Return (label, 填海 note), either may be ''."""
    axes = _selected_axes(state)
    rules = _eligible_rules(state, axes)
    reclaimed = ""
    if not rules:
        # Nothing can go down right now. Two reasons worth acting on:
        # (a) the pool still has candidates but every plot is taken, or
        # (b) the only candidates left need more land than the island has.
        # Either way the island buys a plot so the codex keeps filling.
        if not _future_rules(state, axes):
            return "", ""
        reclaimed = _reclaim_land(state)
        if not reclaimed:
            return "", ""
        rules = _eligible_rules(state, axes)
        if not rules:
            return "", reclaimed
    rng = turn_rng(int(state.sim_seed), int(state.turn), "spawn")
    weights = [_rule_weight(state, rule) for rule in rules]
    rule = _weighted_pick(rng, rules, weights)
    if rule is None:
        return "", reclaimed
    if rng.randrange(10000) >= int(rule["chance_bp"]):
        return "", reclaimed
    kind = str(rule["building_id"])
    cell = _first_cell(state, kind)
    if cell is None:
        return "", reclaimed
    # Building costs funds. This is the late game's real sink: it scales with
    # what is being built, so a grown island keeps spending instead of piling
    # up at the liquid-funds cap. Too expensive this hour → it waits.
    from .simdb import building_build_cost

    cost = building_build_cost(kind, state.land_count())
    spendable = state.spendable_funds() if hasattr(state, "spendable_funds") else int(state.funds)
    if cost > spendable:
        return "", reclaimed
    i, j = cell
    state.funds = int(state.funds) - cost
    placed = state.cell(i, j)
    placed.building = kind
    placed.policy_spawn = True
    placed.spawn_axis = str(rule["axis_id"])
    state.remember_building(kind)
    from .model import BUILDINGS

    label = str(BUILDINGS.get(kind, {}).get("label") or kind)
    if cost:
        # Keep the sign before the number so the funds lines parse like the
        # rest of the history ("資金 -270").
        label += f"（資金 -{cost}）"
    return label, reclaimed


def _try_upgrade(state) -> str:
    """Spend funds raising the level of an existing building.

    This is the recurring sink: it is buyable at every stage, scales with what
    is already built, and its price grows with the building's size and level.
    Returns a short note for the direction line, or ''.
    """
    from .simdb import (
        BASELINE_LAND,
        building_build_cost,
        constant_int,
    )

    max_level = constant_int("upgrade_max_level", 0)
    cost_bp = constant_int("upgrade_cost_bp", 0)
    if max_level <= 0 or cost_bp <= 0:
        return ""
    # Only spend on upgrades with money left over: building still comes first,
    # so the codex fills up before the surplus goes into levels.
    reserve = constant_int("upgrade_funds_floor", 0)
    if int(state.funds) <= reserve:
        return ""
    land = state.land_count()
    candidates = []
    for i, row in enumerate(state.cells):
        for j, cell in enumerate(row):
            if not cell.building or int(cell.level) >= max_level:
                continue
            base = building_build_cost(cell.building, BASELINE_LAND)
            if base <= 0:
                continue
            price = (
                base
                * cost_bp
                * (int(cell.level) + 1)
                // 10000
            )
            # Bigger islands pay more for the same works, same rule as builds.
            extra = max(0, land - BASELINE_LAND)
            price += (price * constant_int("building_cost_land_bp", 0) * extra) // 10000
            spendable = state.spendable_funds() if hasattr(state, "spendable_funds") else int(state.funds)
            if price <= spendable:
                candidates.append((price, i, j, cell))
    if not candidates:
        return ""
    rng = turn_rng(int(state.sim_seed), int(state.turn), "upgrade")
    price, i, j, cell = candidates[rng.randrange(len(candidates))]
    state.funds = int(state.funds) - price
    cell.level = int(cell.level) + 1
    from .model import BUILDINGS

    name = str(BUILDINGS.get(cell.building, {}).get("label") or cell.building)
    return f"自動升級{name}→Lv{cell.level}（資金 -{price}）"


def _adjusted_chance(state, row, axes: Set[str]) -> int:
    """Base chance plus every SQL mod for an axis the island is following.

    When this disaster already has a mod for the secondary axis, buildings
    the primary axis placed can push it further (or damp it), again from
    ``building_axis_effects``.
    """
    chance = int(row["chance_bp"])
    secondary_axis = ""
    primary, secondary = _active_pair(state)
    if primary and secondary:
        secondary_axis = str(policy_row(secondary)["axis_id"])
    mentions_secondary = False
    for axis, delta in disaster_mods(str(row["id"])):
        if axis in axes:
            chance += int(delta)
        if secondary_axis and axis == secondary_axis:
            mentions_secondary = True
    if mentions_secondary:
        chance += _cross_axis_bonus(state, secondary_axis, "disaster")
    chance += season_disaster_weight(state, str(row["id"]))
    return max(0, chance)


def _mark_cell(state) -> Optional[Tuple[int, int]]:
    """An empty land cell with no scar yet.

    A later disaster does not paint over an older mark or a building.
    When the open land is full, the meters and the log still record the
    new disaster and the older scars stay.
    """
    for i in range(state.size):
        for j in range(state.size):
            if not state.is_land(i, j):
                continue
            cell = state.cell(i, j)
            if cell.building or cell.mark:
                continue
            return i, j
    return None


def _clear_policy_building(state) -> str:
    """Remove one SQL-placed building. Empty when none is standing."""
    from .model import BUILDINGS

    for i in range(state.size):
        for j in range(state.size):
            cell = state.cell(i, j)
            if not cell.policy_spawn or not cell.building:
                continue
            label = str(BUILDINGS.get(cell.building, {}).get("label") or cell.building)
            cell.building = None
            cell.policy_spawn = False
            cell.struck = ""
            return label
    return ""


def sql_building_removal(state, disaster_id: str) -> str:
    """Remove a SQL-placed building only when disaster_effects says so.

    A row with stat ``building`` and a negative amount is that order.
    Meter-only rows leave the building up.
    """
    removes = any(
        stat == "building" and int(amount) < 0
        for stat, amount in disaster_effects(disaster_id)
    )
    if not removes:
        return ""
    return _clear_policy_building(state)


def mitigate_disaster_effects(state, disaster_id: str, effects):
    """Shrink SQL disaster losses when a standing 防災設施 covers this strike.

    The reduce amounts come from ``disaster_mitigations``. A building only
    helps while it is on the island, and the saved amount never exceeds the
    loss that disaster actually asked for. Returns the reduced effects and
    one log line per building that saved something.
    """
    from .model import BUILDINGS

    remaining = {str(stat): int(amount) for stat, amount in effects}
    order = [str(stat) for stat, _amount in effects]
    saved_by_building = {}
    building_order = []
    for row in disaster_mitigations(disaster_id):
        kind = str(row["building_id"])
        if state.building_count(kind) <= 0:
            continue
        stat = str(row["stat"])
        reduce_amount = int(row["reduce_amount"])
        if reduce_amount <= 0 or stat not in remaining:
            continue
        current = remaining[stat]
        if current >= 0:
            continue
        saved = min(reduce_amount, -current)
        if saved <= 0:
            continue
        remaining[stat] = current + saved
        if kind not in saved_by_building:
            building_order.append(kind)
            saved_by_building[kind] = 0
        saved_by_building[kind] += saved
    notes = []
    for kind in building_order:
        label = str(BUILDINGS.get(kind, {}).get("label") or kind)
        notes.append(f"因{label}，損失減少 {saved_by_building[kind]}")
    mitigated = [(stat, remaining[stat]) for stat in order]
    return mitigated, notes


def stamp_sql_disaster(state, disaster_id: str) -> str:
    """Apply one SQL disaster to the meters and leave its mark on the map.

    Effects and the mark color/shape come from the disasters tables. The
    terrain kind is unchanged, so 海／淺灘 stay what they were.
    """
    visual = disaster_visual(disaster_id)
    if visual is None:
        return ""
    # Severity scales with island size, so a big island feels the same disaster
    # harder instead of it becoming noise against large meters.
    effects, _notes = mitigate_disaster_effects(
        state,
        disaster_id,
        disaster_effects_for(disaster_id, state.land_count()),
    )
    for stat, amount in effects:
        if stat == "funds":
            state.funds = max(0, int(state.funds) + int(amount))
        elif stat == "food":
            state.food = max(0, int(state.food) + int(amount))
        elif stat == "people":
            state.population = max(
                0, min(20000, int(state.population) + int(amount))
            )
    removed = sql_building_removal(state, disaster_id)
    coord = _mark_cell(state)
    if coord is not None:
        cell = state.cell(*coord)
        cell.mark = str(visual["mark"])
        cell.mark_shape = str(visual["mark_shape"] or "circle")
        cell.mark_color = (
            int(visual["mark_r"]),
            int(visual["mark_g"]),
            int(visual["mark_b"]),
        )
    label = str(visual["label"])
    if removed:
        label += f"（拆除{removed}）"
    return label


def _disaster_strike_chance_bp(state) -> int:
    """Chance (in basis points) that this hour brings a disaster.

    One number from SQL: a low base at the starting size, rising with land so
    a bigger island has more to lose, capped so it never becomes constant.
    The season shifts it a little, so a week has a rhythm instead of a flat
    dice roll.
    """
    base = constant_int("disaster_chance_bp", 0)
    per_land = constant_int("disaster_chance_land_bp", 0)
    cap = constant_int("disaster_chance_cap_bp", 10000)
    extra = max(0, int(state.land_count()) - BASELINE_LAND)
    return min(cap, max(0, base + per_land * extra + season_delta(state)))


def _try_disaster(state, total: Dict[str, int]) -> Tuple[str, int, List[str]]:
    """Maybe apply one SQL disaster. Return its label, the food delta, and notes.

    Whether a disaster happens is one SQL chance that grows with the island;
    the disaster tables only decide *which* one. A quiet hour is the normal
    case at the start, and a strike stays an event even on a large island.
    """
    axes = _selected_axes(state)
    rows = list(disasters())
    weights = [_adjusted_chance(state, row, axes) for row in rows]
    strike = sum(weights)
    if strike <= 0:
        return "", 0, []
    rng = turn_rng(int(state.sim_seed), int(state.turn), "disaster")
    chance_bp = _disaster_strike_chance_bp(state)
    if chance_bp <= 0 or rng.randrange(10000) >= chance_bp:
        return "", 0, []
    roll = rng.randrange(strike)
    acc = 0
    chosen = rows[-1]
    for row, weight in zip(rows, weights):
        acc += weight
        if roll < acc:
            chosen = row
            break
    food_hit = 0
    effects, mitigation_notes = mitigate_disaster_effects(
        state,
        str(chosen["id"]),
        disaster_effects_for(str(chosen["id"]), state.land_count()),
    )
    for stat, amount in effects:
        if stat in total:
            total[stat] += int(amount)
        if stat == "food":
            food_hit += int(amount)
    removed = sql_building_removal(state, str(chosen["id"]))
    # The mark is stored on a land cell. Meter changes stay in ``total``
    # and are applied with the rest of the hour.
    visual = disaster_visual(str(chosen["id"]))
    coord = _mark_cell(state)
    if visual is not None and coord is not None:
        cell = state.cell(*coord)
        cell.mark = str(visual["mark"])
        cell.mark_shape = str(visual["mark_shape"] or "circle")
        cell.mark_color = (
            int(visual["mark_r"]),
            int(visual["mark_g"]),
            int(visual["mark_b"]),
        )
    label = str(chosen["label"])
    if removed:
        label += f"（拆除{removed}）"
    return label, food_hit, mitigation_notes


def _clip_delta(current: int, delta: int, lo: int = 0, hi: Optional[int] = None) -> int:
    """The part of ``delta`` that actually moves a meter already inside its range."""
    current = int(current)
    delta = int(delta)
    if delta < 0:
        if current <= lo:
            return 0
        return -min(-delta, current - lo)
    if delta > 0 and hi is not None:
        if current >= hi:
            return 0
        return min(delta, hi - current)
    return delta


def _landed_totals(state, total: Dict[str, int]) -> Dict[str, int]:
    """Deltas the 方向 line should print: what the meters actually accept."""
    funds_lo = state.war_spend_floor() if hasattr(state, "war_spend_floor") else 0
    military_lo = max(0, int(getattr(state, "_military_floor", 0) or 0))
    return {
        "funds": _clip_delta(state.funds, total["funds"], lo=funds_lo),
        "food": _clip_delta(state.food, total["food"]),
        "people": _clip_delta(state.population, total["people"], hi=20000),
        "military": _clip_delta(state.military, total["military"], lo=military_lo, hi=9999),
    }


def _apply_totals(state, total: Dict[str, int]) -> None:
    """Apply policy and disaster deltas. Food, funds, and population stay at 0 or above."""
    landed = _landed_totals(state, total)
    funds_lo = state.war_spend_floor() if hasattr(state, "war_spend_floor") else 0
    military_lo = max(0, int(getattr(state, "_military_floor", 0) or 0))
    funds_before = int(state.funds)
    military_before = int(state.military)
    funds_now = funds_before + landed["funds"]
    military_now = military_before + landed["military"]
    # 下限只擋住繼續往下扣，不會把已經低於下限的資金或軍備補上去。
    if funds_lo and funds_before >= funds_lo:
        funds_now = max(funds_lo, funds_now)
    if military_lo and military_before >= military_lo:
        military_now = max(military_lo, military_now)
    state.funds = max(0, funds_now)
    state.food = max(0, int(state.food) + landed["food"])
    state.population = max(0, min(20000, int(state.population) + landed["people"]))
    state.military = max(0, min(9999, military_now))


def _format_line(
    primary: str,
    secondary: str,
    total: Dict[str, int],
    spawned: str,
    disaster: str,
) -> str:
    primary_label = str(policy_row(primary)["label"])
    text = f"方向：{primary_label}"
    if secondary:
        text += "＋" + str(policy_row(secondary)["label"])
    bits = []
    for stat in STATS:
        value = int(total[stat])
        if not value:
            continue
        sign = f"+{value}" if value > 0 else str(value)
        bits.append(f"{STAT_LABELS[stat]} {sign}")
    if bits:
        text += "；" + "、".join(bits)
    if spawned:
        text += f"；自動建設{spawned}"
    if disaster:
        text += f"；{disaster}"
    return text


def run_autonomous_turn(state) -> List[str]:
    """Apply the chosen direction. Empty when no primary policy is set.

    Existing terrain and the rest of ``next_turn`` stay in charge of the map.
    This step only moves the four idle stats, may set one building on a legal
    tile, and may name one SQL disaster. It does not retile 海／淺灘.
    """
    primary, secondary = _active_pair(state)
    if not primary:
        return []
    total = direction_deltas(state)
    disaster, food_hit, mitigation_notes = _try_disaster(state, total)
    landed = _landed_totals(state, total)
    _apply_totals(state, total)
    spawned, reclaimed = _try_spawn(state)
    line = _format_line(primary, secondary, landed, spawned, disaster)
    if reclaimed:
        line += f"；{reclaimed}"
    # The recurring sink: when this hour did not place a building, spend the
    # surplus upgrading what is already standing.
    upgraded = "" if spawned else _try_upgrade(state)
    if upgraded:
        line += f"；{upgraded}"
    lines = [line]
    # 防災設施少扣的量另寫一行，歷史記錄才對得上實際損失。
    lines.extend(mitigation_notes)
    # A new season starts on this hour: say so once, so a week's log shows the
    # cycle instead of the yields quietly changing.
    season_note = season_change_note(state)
    if season_note:
        lines.append(season_note)
    # A disaster that spends the last of the food stays at 0 and is announced.
    if food_hit < 0 and int(state.food) == 0 and disaster:
        name = disaster.split("（", 1)[0]
        lines.append(f"警報：{name}，糧食見底")
    if disaster:
        # 顧問與「災害頻繁」類的成就都看這份記錄。
        state.note_disaster(int(state.turn))
    return lines
