"""島際關係與交戰：鄰島自己過回合，關係惡化後互相攻擊。

鄰島名單、軸的敵意／親和、關係稱呼、攻擊種類與傷害都在
``hakoniwa/sql/island_relations.sql``。玩家不下令開戰。每小時本島結算完
之後，系統讓每一座鄰島走同一套 ``next_turn``，再依雙方主方針的軸改關係，
掉到交惡門檻才抽攻擊。傷害寫進本島歷史記錄，量表對帳仍成立。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .autonomy import turn_rng
from .simdb import (
    axis_temper,
    constant_int,
    island_attack_effects,
    island_attacks,
    neighbor_island_rows,
    policy_row,
    relation_band_for,
)

STAT_ATTR = {
    "funds": "funds",
    "food": "food",
    "people": "population",
    "military": "military",
}
STAT_LABELS = {
    "funds": "資金",
    "food": "糧食",
    "people": "人口",
    "military": "軍備",
}


def _home_axes(state) -> str:
    primary = str(getattr(state, "direction_primary", "") or "").strip()
    row = policy_row(primary) if primary else None
    return str(row["axis_id"]) if row is not None else ""


def _clamp_relation(score: int) -> int:
    lo = constant_int("relation_min", -100)
    hi = constant_int("relation_max", 100)
    return max(lo, min(hi, int(score)))


def relation_drift(axis_a: str, axis_b: str) -> int:
    """Hourly relation change from the two primary axes."""
    host_a, aff_a = axis_temper(axis_a)
    host_b, aff_b = axis_temper(axis_b)
    return int(aff_a) + int(aff_b) - int(host_a) - int(host_b)


def band_label(score: int) -> str:
    row = relation_band_for(score)
    return str(row["label"]) if row is not None else "平常"


def _spawn_neighbor(row) -> "object":
    from .model import IslandState

    island = IslandState.new_game(island_id=str(row["id"]), name=str(row["name"]))
    island.sim_seed = int(row["sim_seed"])
    island.set_direction(str(row["primary_policy"]), str(row["secondary_policy"]))
    island.funds = int(row["start_funds"])
    island.food = int(row["start_food"])
    island.population = int(row["start_people"])
    island.military = int(row["start_military"])
    island._skip_archipelago = True
    return island


def ensure_neighbors(home) -> None:
    """Seed missing NPC islands and relation scores from SQL."""
    if str(getattr(home, "island_id", "") or "") != "home":
        return
    if getattr(home, "_skip_archipelago", False):
        return
    rows = neighbor_island_rows()
    if not rows:
        return
    start = constant_int("relation_start", 18)
    stored = dict(getattr(home, "neighbors", None) or {})
    relations = dict(getattr(home, "relations", None) or {})
    bands = dict(getattr(home, "relation_bands", None) or {})
    cool = dict(getattr(home, "relation_cooldowns", None) or {})
    from .model import IslandState

    live: Dict[str, dict] = {}
    for row in rows:
        nid = str(row["id"])
        blob = stored.get(nid)
        if isinstance(blob, dict) and blob.get("cells"):
            island = IslandState.from_dict(blob)
            island.island_id = nid
            island.name = str(row["name"] or island.name)
        else:
            island = _spawn_neighbor(row)
        island._skip_archipelago = True
        live[nid] = island.to_dict()
        if nid not in relations:
            relations[nid] = start
        if nid not in bands:
            bands[nid] = band_label(int(relations[nid]))
        cool.setdefault(nid, 0)
    home.neighbors = live
    home.relations = {nid: _clamp_relation(relations[nid]) for nid in live}
    home.relation_bands = {nid: bands.get(nid, band_label(home.relations[nid])) for nid in live}
    home.relation_cooldowns = {nid: max(0, int(cool.get(nid, 0))) for nid in live}


def _load_neighbor(home, nid: str):
    from .model import IslandState

    blob = (home.neighbors or {}).get(nid)
    if not isinstance(blob, dict):
        return None
    island = IslandState.from_dict(blob)
    island.island_id = nid
    island._skip_archipelago = True
    return island


def _store_neighbor(home, island) -> None:
    island._skip_archipelago = True
    home.neighbors[island.island_id] = island.to_dict()


def _primary_axis(state) -> str:
    return _home_axes(state)


def _attack_chance_bp(attacker, base_bp: int) -> int:
    axis = _primary_axis(attacker)
    chance = int(base_bp)
    if axis == "mil":
        chance += constant_int("relation_mil_chance_bp", 0)
    elif axis in ("trd", "wel", "cul"):
        chance += constant_int("relation_peace_chance_bp", 0)
    return max(0, min(10000, chance))


def _defense_keep_bp(defender) -> int:
    """Share of the hit that still lands after the defender's military."""
    per = constant_int("relation_defense_bp_per_10", 0)
    cap = constant_int("relation_defense_cap_bp", 0)
    cut = min(cap, (max(0, int(defender.military)) // 10) * per)
    return max(0, 10000 - cut)


def _effect_amount(row, attacker_military: int) -> int:
    amount = int(row["amount"])
    scale = int(row["scale_per_10_military"] or 0)
    cap = constant_int("relation_scale_military_cap", 40)
    used = min(max(0, int(attacker_military)), max(0, cap))
    extra = (used // 10) * scale
    total = amount + extra
    if amount < 0:
        return min(0, total)
    if amount > 0:
        return max(0, total)
    return 0


def _apply_hit(defender, stat: str, delta: int) -> int:
    """Move one meter and return the landed delta (never below the floor)."""
    attr = STAT_ATTR.get(stat)
    if not attr or delta == 0:
        return 0
    current = int(getattr(defender, attr))
    if stat == "funds" and delta < 0:
        floor = constant_int("relation_funds_floor", 0)
        if current <= floor:
            return 0
        hit = min(-delta, current - floor)
        setattr(defender, attr, current - hit)
        return -hit
    if stat == "food":
        floor = constant_int("relation_food_floor", 0)
        cap = constant_int("relation_food_hit_cap", 0)
        if delta < 0:
            if current <= floor:
                return 0
            hit = min(-delta, current - floor)
            if cap > 0:
                hit = min(hit, cap)
            setattr(defender, attr, current - hit)
            return -hit
    if stat == "people":
        floor = constant_int("relation_people_floor", 0)
        if delta < 0:
            if current <= floor:
                return 0
            hit = min(-delta, current - floor)
            setattr(defender, attr, current - hit)
            return -hit
    hi = 20000 if stat == "people" else (9999 if stat == "military" else None)
    if delta < 0:
        landed = -min(-delta, current)
        setattr(defender, attr, current + landed)
        return landed
    nxt = current + delta
    if hi is not None:
        nxt = min(hi, nxt)
    setattr(defender, attr, max(0, nxt))
    return nxt - current


def _format_deltas(landed: Dict[str, int]) -> str:
    bits = []
    for stat in ("funds", "food", "people", "military"):
        value = int(landed.get(stat, 0))
        if not value:
            continue
        label = STAT_LABELS[stat]
        if stat == "people" and value < 0:
            bits.append(f"{label} −{-value}")
        elif value > 0:
            bits.append(f"{label} +{value}")
        else:
            bits.append(f"{label} {value}")
    return "、".join(bits)


def _pick_attack(relation: int, attacker, rng) -> Optional[object]:
    rows = [
        row
        for row in island_attacks()
        if int(relation) <= int(row["max_relation"])
        and int(attacker.military) >= int(row["min_military"])
    ]
    if not rows:
        return None
    weights = [max(1, int(row["weight"])) for row in rows]
    pick = rng.randrange(sum(weights))
    acc = 0
    chosen = rows[-1]
    for row, weight in zip(rows, weights):
        acc += weight
        if pick < acc:
            chosen = row
            break
    chance = _attack_chance_bp(attacker, int(chosen["chance_bp"]))
    if chance <= 0 or rng.randrange(10000) >= chance:
        return None
    return chosen


def _resolve_attack(attacker, defender, attack, home_is_defender: bool) -> Tuple[str, Dict[str, int]]:
    cost = max(0, int(attack["military_cost"]))
    if cost:
        attacker.military = max(0, int(attacker.military) - cost)
    keep_bp = _defense_keep_bp(defender)
    landed: Dict[str, int] = {}
    for row in island_attack_effects(str(attack["id"])):
        raw = _effect_amount(row, int(attacker.military) + cost)
        if raw < 0:
            raw = -(((-raw) * keep_bp + 5000) // 10000)
        landed[str(row["stat"])] = _apply_hit(defender, str(row["stat"]), raw)
    label = str(attack["label"])
    if home_is_defender:
        line = f"島際來襲：{attacker.name}對本島發動{label}"
    else:
        line = f"島際出擊：本島對{defender.name}發動{label}"
    detail = _format_deltas(landed)
    if home_is_defender and detail:
        # 本島量表有動，數字寫進歷史記錄，對帳才加得回去。
        line += f"；{detail}"
    elif detail:
        # 出擊打在鄰島上。不要寫成「資金 -N」，否則本島對帳會把鄰島的損失算進來。
        line += "；對方受損"
    if cost and not home_is_defender:
        line += f"；軍備 -{cost}"
    return line, landed


def _maybe_attack(home, neighbor, relation: int, cooldown: int) -> Tuple[List[str], int]:
    notes: List[str] = []
    hostile = constant_int("relation_hostile", -40)
    min_turn = constant_int("relation_attack_min_turn", 8)
    if int(home.turn) < min_turn or int(relation) > hostile:
        return notes, cooldown
    if cooldown > 0:
        return notes, cooldown - 1

    fired = False
    # Neighbour strikes first when it is the more aggressive side; home still
    # answers on the same hour when its own roll succeeds. Both sides act
    # without a player order.
    rng_n = turn_rng(int(home.sim_seed), int(home.turn), f"atk:{neighbor.island_id}:in")
    incoming = _pick_attack(relation, neighbor, rng_n)
    if incoming is not None:
        line, landed = _resolve_attack(neighbor, home, incoming, True)
        notes.append(line)
        if any(landed.values()):
            # 警報行不重複寫資金／糧食數字，避免歷史記錄對帳加兩次。
            notes.append(f"警報：{neighbor.name}對本島發動{incoming['label']}")
        fired = True

    rng_h = turn_rng(int(home.sim_seed), int(home.turn), f"atk:{neighbor.island_id}:out")
    outgoing = _pick_attack(relation, home, rng_h)
    if outgoing is not None:
        line, _landed = _resolve_attack(home, neighbor, outgoing, False)
        notes.append(line)
        fired = True

    if fired:
        cooldown = constant_int("relation_attack_cooldown", 4)
        # A hit pushes the pair further into war.
        home.relations[neighbor.island_id] = _clamp_relation(int(relation) - 3)
    return notes, cooldown


def run_archipelago(home) -> List[str]:
    """Advance NPC islands, drift relations, and settle any attacks."""
    if str(getattr(home, "island_id", "") or "") != "home":
        return []
    if getattr(home, "_skip_archipelago", False):
        return []
    ensure_neighbors(home)
    if not home.neighbors:
        return []

    notes: List[str] = []
    home_axis = _home_axes(home)
    for nid in list(home.neighbors.keys()):
        neighbor = _load_neighbor(home, nid)
        if neighbor is None:
            continue
        neighbor.next_turn()
        _store_neighbor(home, neighbor)

        before = int(home.relations.get(nid, constant_int("relation_start", 18)))
        drift = relation_drift(home_axis, _primary_axis(neighbor))
        after = _clamp_relation(before + drift)
        home.relations[nid] = after
        label = band_label(after)
        prev_label = str((home.relation_bands or {}).get(nid) or band_label(before))
        home.relation_bands[nid] = label
        if label != prev_label:
            notes.append(
                f"島際：與{neighbor.name}關係轉為{label}（{after}）"
            )

        cool = int((home.relation_cooldowns or {}).get(nid, 0))
        attack_notes, cool = _maybe_attack(home, neighbor, after, cool)
        notes.extend(attack_notes)
        home.relation_cooldowns[nid] = cool
        _store_neighbor(home, neighbor)

    return notes


def neighbor_snapshot(home, island_id: str):
    """Live NPC island for 觀光. None when the id is not a neighbour."""
    ensure_neighbors(home)
    blob = (getattr(home, "neighbors", None) or {}).get(str(island_id))
    if not isinstance(blob, dict):
        return None
    from .model import IslandState

    island = IslandState.from_dict(blob)
    island.island_id = str(island_id)
    island._skip_archipelago = True
    return island
