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
    if stat == "military" and delta < 0:
        floor = constant_int("relation_military_floor", 0)
        if current <= floor:
            return 0
        hit = min(-delta, current - floor)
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


def _resolve_attack(
    attacker,
    defender,
    attack,
    home_is_defender: bool,
    peer: bool = False,
) -> Tuple[str, Dict[str, int]]:
    cost = max(0, int(attack["military_cost"]))
    if cost:
        floor = constant_int("relation_military_floor", 0)
        attacker.military = max(floor, int(attacker.military) - cost)
    keep_bp = _defense_keep_bp(defender)
    landed: Dict[str, int] = {}
    for row in island_attack_effects(str(attack["id"])):
        raw = _effect_amount(row, int(attacker.military) + cost)
        if raw < 0:
            raw = -(((-raw) * keep_bp + 5000) // 10000)
        landed[str(row["stat"])] = _apply_hit(defender, str(row["stat"]), raw)
    label = str(attack["label"])
    if peer:
        line = f"島際交戰：{attacker.name}對{defender.name}發動{label}"
    elif home_is_defender:
        line = f"島際來襲：{attacker.name}對本島發動{label}"
    else:
        line = f"島際出擊：本島對{defender.name}發動{label}"
    detail = _format_deltas(landed)
    if home_is_defender and not peer and detail:
        # 本島量表有動，數字寫進歷史記錄，對帳才加得回去。
        line += f"；{detail}"
    elif detail:
        # 打在鄰島上。不要寫成「資金 -N」，否則本島對帳會把鄰島的損失算進來。
        line += "；對方受損"
    if cost and not home_is_defender and not peer:
        line += f"；軍備 -{cost}"
    scar = _leave_scar(defender, str(attack["id"]))
    if scar:
        line += f"；{scar}"
    return line, landed


def _leave_scar(defender, attack_id: str) -> str:
    """Leave a mark on one land cell. Uses the existing disaster-mark fields."""
    cells = [
        (i, j)
        for i in range(defender.size)
        for j in range(defender.size)
        if defender.is_land(i, j) and not defender.cell(i, j).mark
    ]
    if not cells:
        return ""
    rng = turn_rng(int(defender.sim_seed), int(defender.turn), f"scar:{attack_id}")
    i, j = cells[rng.randrange(len(cells))]
    cell = defender.cell(i, j)
    # 砲擊留彈坑；其餘攻擊在空地上留既有災害印，不另做畫法。
    if attack_id == "strike" and cell.terrain in ("dirt", "grass") and not cell.building:
        cell.terrain = "crater"
        return f"彈坑 ({i},{j})"
    cell.mark = "raid"
    cell.mark_shape = "cross"
    cell.mark_color = (160, 48, 48)
    return f"戰痕 ({i},{j})"


def _move_refugees(attacker, defender, landed: Dict[str, int], home) -> str:
    """Half of the people an attack drove off settle on the attacking island."""
    lost = -int(landed.get("people", 0) or 0)
    if lost <= 0:
        return ""
    share = max(0, constant_int("relation_refugee_share_bp", 0))
    # 打掉 1 人時一半仍要能走成 1 名難民，否則封鎖／砲擊永遠沒有人流動。
    moved = (lost * share + 5000) // 10000 if share else 0
    room = max(0, 20000 - int(attacker.population))
    moved = min(moved, room, lost)
    if moved <= 0:
        return ""
    attacker.population = int(attacker.population) + moved
    if attacker is home:
        return f"島際難民：從{defender.name}流入本島，人口 +{moved}"
    if defender is home:
        return f"島際難民：本島有人逃往{attacker.name}"
    return f"島際難民：{defender.name}有人逃往{attacker.name}"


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
        refugee = _move_refugees(neighbor, home, landed, home)
        if refugee:
            notes.append(refugee)
        if any(landed.values()):
            # 警報行不重複寫資金／糧食數字，避免歷史記錄對帳加兩次。
            notes.append(f"警報：{neighbor.name}對本島發動{incoming['label']}")
        fired = True

    rng_h = turn_rng(int(home.sim_seed), int(home.turn), f"atk:{neighbor.island_id}:out")
    outgoing = _pick_attack(relation, home, rng_h)
    if outgoing is not None:
        line, landed = _resolve_attack(home, neighbor, outgoing, False)
        notes.append(line)
        refugee = _move_refugees(home, neighbor, landed, home)
        if refugee:
            notes.append(refugee)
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
        neighbor._spend_floor, neighbor._military_floor = war_floors_for(home, nid)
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
        notes.extend(_maybe_dispatch_mecha(home, neighbor, after))

    notes.extend(_settle_neighbor_pairs(home))
    notes.extend(_recover_war_military(home))
    return notes


def _maybe_dispatch_mecha(home, neighbor, relation: int) -> List[str]:
    """Hostile neighbours may send a mecha monster onto the home island."""
    notes: List[str] = []
    threshold = constant_int("mecha_dispatch_relation", -40)
    chance = constant_int("mecha_dispatch_chance_bp", 0)
    if chance <= 0 or int(relation) > threshold:
        return notes
    if int(getattr(home, "turn", 1) or 1) < 56:
        return notes
    if home.monsters:
        return notes
    rng = turn_rng(int(home.sim_seed), int(home.turn), f"mecha:{neighbor.island_id}")
    if rng.randrange(10000) >= chance:
        return notes
    monster = home.spawn_monster(kind="mecha_inora")
    if monster is None:
        return notes
    notes.append(
        f"怪獸派遣：{neighbor.name}派來{monster.label()} ({monster.i},{monster.j})"
    )
    return notes


def _pair_key(a: str, b: str) -> str:
    left, right = sorted((str(a), str(b)))
    return f"{left}|{right}"


def _settle_neighbor_pairs(home) -> List[str]:
    """Neighbour islands drift and fight each other, not only the home island."""
    notes: List[str] = []
    ids = sorted(home.neighbors.keys())
    start = constant_int("relation_start", 18)
    pairs = dict(getattr(home, "pair_relations", None) or {})
    bands = dict(getattr(home, "pair_bands", None) or {})
    cools = dict(getattr(home, "pair_cooldowns", None) or {})
    for i, left_id in enumerate(ids):
        for right_id in ids[i + 1 :]:
            key = _pair_key(left_id, right_id)
            left = _load_neighbor(home, left_id)
            right = _load_neighbor(home, right_id)
            if left is None or right is None:
                continue
            before = int(pairs.get(key, start))
            after = _clamp_relation(
                before + relation_drift(_primary_axis(left), _primary_axis(right))
            )
            pairs[key] = after
            label = band_label(after)
            prev = str(bands.get(key) or band_label(before))
            bands[key] = label
            if label != prev:
                notes.append(
                    f"島際：{left.name}與{right.name}關係轉為{label}（{after}）"
                )
            cool = int(cools.get(key, 0))
            attack_notes, cool, after = _maybe_pair_attack(
                home, left, right, after, cool
            )
            pairs[key] = after
            bands[key] = band_label(after)
            cools[key] = cool
            notes.extend(attack_notes)
            _store_neighbor(home, left)
            _store_neighbor(home, right)
    home.pair_relations = pairs
    home.pair_bands = bands
    home.pair_cooldowns = cools
    return notes


def _maybe_pair_attack(home, left, right, relation: int, cooldown: int):
    notes: List[str] = []
    hostile = constant_int("relation_hostile", -40)
    min_turn = constant_int("relation_attack_min_turn", 8)
    if int(home.turn) < min_turn or int(relation) > hostile:
        return notes, cooldown, relation
    if cooldown > 0:
        return notes, cooldown - 1, relation

    fired = False
    rng_l = turn_rng(
        int(home.sim_seed), int(home.turn), f"pair:{left.island_id}:{right.island_id}"
    )
    hit_r = _pick_attack(relation, left, rng_l)
    if hit_r is not None:
        line, landed = _resolve_attack(left, right, hit_r, False, peer=True)
        notes.append(line)
        refugee = _move_refugees(left, right, landed, home)
        if refugee:
            notes.append(refugee)
        fired = True

    rng_r = turn_rng(
        int(home.sim_seed), int(home.turn), f"pair:{right.island_id}:{left.island_id}"
    )
    hit_l = _pick_attack(relation, right, rng_r)
    if hit_l is not None:
        line, landed = _resolve_attack(right, left, hit_l, False, peer=True)
        notes.append(line)
        refugee = _move_refugees(right, left, landed, home)
        if refugee:
            notes.append(refugee)
        fired = True

    if fired:
        cooldown = constant_int("relation_attack_cooldown", 4)
        relation = _clamp_relation(int(relation) - 3)
    return notes, cooldown, relation


def war_floors_for(home, island_id: str) -> Tuple[int, int]:
    """Funds and military floors while this island is in a hostile relation."""
    if not _island_at_war(home, island_id):
        return 0, 0
    return (
        constant_int("relation_funds_floor", 0),
        constant_int("relation_military_floor", 0),
    )


def _island_at_war(home, island_id: str) -> bool:
    hostile = constant_int("relation_hostile", -40)
    island_id = str(island_id)
    if island_id == "home":
        return any(int(score) <= hostile for score in (home.relations or {}).values())
    if int((home.relations or {}).get(island_id, 0)) <= hostile:
        return True
    for key, score in (getattr(home, "pair_relations", None) or {}).items():
        if island_id in str(key).split("|") and int(score) <= hostile:
            return True
    return False


def _recover_war_military(home) -> List[str]:
    """Hostile islands rebuild a little military so fighting does not empty them."""
    notes: List[str] = []
    step = constant_int("relation_military_recover", 0)
    floor = constant_int("relation_military_floor", 0)
    if step <= 0:
        return notes
    starts = {str(row["id"]): int(row["start_military"]) for row in neighbor_island_rows()}
    if _island_at_war(home, "home"):
        target = max(floor, int(home.military))
        # 本島方針自己會加軍備；只在被打到下限時補回，避免停在 0。
        if int(home.military) < floor:
            gain = min(step, floor - int(home.military))
            home.military = int(home.military) + gain
            notes.append(f"島際整備：軍備 +{gain}")
        del target
    for nid in list(home.neighbors.keys()):
        if not _island_at_war(home, nid):
            continue
        neighbor = _load_neighbor(home, nid)
        if neighbor is None:
            continue
        target = max(floor, starts.get(nid, floor))
        if int(neighbor.military) < target:
            neighbor.military = min(target, int(neighbor.military) + step)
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
