"""Hourly weather and classic island events, driven by SQL tables.

Weather, meteors, subsidence, buried treasure, ore veins, famine ruin, and
friendly neighbour trade all roll from ``hakoniwa_sim.sql``. The island runs
them itself each settled hour. Tests that mute fire and tsunami also mute
this layer, so a silenced turn stays quiet.
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from .autonomy import turn_rng
from .grid import neighbors
from .simdb import (
    constant_int,
    island_event,
    island_events,
    season_event_delta,
    season_weather_delta,
    weather_effects,
    weathers,
)

Coord = Tuple[int, int]
FAMINE_TARGETS = ("farm", "factory", "missile_base", "defense")
EVENT_MARKS = {
    "meteor": ((180, 180, 190), "circle"),
    "giant_meteor": ((210, 210, 220), "ring"),
    "subsidence": ((90, 140, 170), "bar"),
    "famine_ruin": ((160, 110, 70), "square"),
}


def events_silenced() -> bool:
    from . import model as model_mod

    if not bool(getattr(model_mod, "ISLAND_EVENTS_ENABLED", True)):
        return True
    if (
        float(getattr(model_mod, "FIRE_BASE_CHANCE", 1.0)) <= 0
        and float(getattr(model_mod, "TSUNAMI_BASE_CHANCE", 1.0)) <= 0
    ):
        return True
    return False


def _rng(state, tag: str):
    return turn_rng(int(getattr(state, "sim_seed", 1) or 1), int(state.turn), tag)


def _season_id(state) -> str:
    from .season import current_season

    row = current_season(state)
    return str(row["id"]) if row is not None else ""


def _drop_monster(state, i: int, j: int, notes: List[str], why: str) -> None:
    monster = state.monster_at(i, j)
    if monster is None:
        return
    state.monsters = [m for m in state.monsters if not (m.i == i and m.j == j)]
    notes.append(f"{why}捲走怪獸 ({i},{j})")


def _mark_scar(cell, event_id: str) -> None:
    color, shape = EVENT_MARKS.get(event_id, ((160, 160, 160), "circle"))
    cell.mark = event_id
    cell.mark_color = color
    cell.mark_shape = shape
    cell.struck = ""
    cell.struck_cost = ""


def _sink_sea(state, i: int, j: int, notes: List[str], why: str) -> None:
    from .model import Cell

    _drop_monster(state, i, j, notes, why)
    state.cells[i][j] = Cell("sea")


def _to_shallow(state, i: int, j: int, notes: List[str], why: str) -> None:
    from .model import Cell, LAND_TERRAINS

    cell = state.cell(i, j)
    if cell.terrain == "sea":
        return
    _drop_monster(state, i, j, notes, why)
    if cell.terrain in LAND_TERRAINS or cell.terrain in ("shallow", "oilfield"):
        state.cells[i][j] = Cell("shallow")


def _raze_land(state, i: int, j: int, event_id: str, notes: List[str], why: str) -> None:
    from .model import BUILDINGS, LAND_TERRAINS, TERRAIN

    cell = state.cell(i, j)
    if cell.terrain not in LAND_TERRAINS:
        return
    held = state._policy_hold_note(cell, i, j, why)
    if held:
        notes.append(held)
        _mark_scar(cell, event_id)
        return
    _drop_monster(state, i, j, notes, why)
    parts: List[str] = []
    if cell.building:
        parts.append(BUILDINGS.get(cell.building, {}).get("label", cell.building))
        cell.building = None
        cell.level = 0
        cell.policy_spawn = False
        cell.spawn_axis = ""
    if cell.terrain != "dirt":
        parts.append(TERRAIN[cell.terrain]["label"])
        cell.terrain = "dirt"
        cell.trees = 0
    _mark_scar(cell, event_id)
    label = "、".join(parts) if parts else "陸地"
    notes.append(f"{why}！{label}→荒地 ({i},{j})")


def _pick_weighted(rng, rows: Sequence, weight_of) -> Optional[object]:
    bag = []
    for row in rows:
        weight = max(0, int(weight_of(row)))
        if weight:
            bag.extend([row] * weight)
    if not bag:
        return None
    return bag[rng.randrange(len(bag))]


def apply_weather(state) -> List[str]:
    """Roll this hour's weather and apply the SQL effect, if any."""
    notes: List[str] = []
    if events_silenced():
        return notes
    rows = list(weathers())
    if not rows:
        return notes
    season = _season_id(state)
    rng = _rng(state, "weather")

    def weight_of(row) -> int:
        base = int(row["weight"])
        if season:
            base += season_weather_delta(season, str(row["id"]))
        return base

    picked = _pick_weighted(rng, rows, weight_of)
    if picked is None:
        return notes
    weather_id = str(picked["id"])
    state.weather = weather_id
    notes.append(f"天氣：{picked['label']}（{picked['blurb']}）")
    for effect in weather_effects(weather_id):
        if rng.randrange(10000) >= int(effect["chance_bp"]):
            continue
        kind = str(effect["kind"])
        amount = int(effect["amount"])
        if kind == "forest_trees" and amount:
            grown = 0
            from .model import TREE_MAX, clamp_trees

            for row in state.cells:
                for cell in row:
                    if cell.terrain != "forest":
                        continue
                    before = int(cell.trees or 0)
                    cell.trees = clamp_trees(before + amount)
                    if cell.trees > before:
                        grown += 1
            if grown:
                notes.append(f"降雨潤林：{grown} 片森各 +{amount}本（上限 {TREE_MAX}）")
        elif kind == "blackout_funds" and amount:
            lost = state.take_funds(amount)
            if lost:
                notes.append(f"雷電停電 資金 -{lost}")
        elif kind == "quarry_funds" and amount:
            quarries = state.building_count("quarry")
            if quarries:
                lost = state.take_funds(amount * quarries)
                if lost:
                    notes.append(f"雪阻採掘 資金 -{lost}")
        elif kind == "drought_pop" and amount:
            cities = state.building_count("city")
            if cities and state.population > 0:
                drop = min(state.population, amount * cities)
                state.population -= drop
                notes.append(f"日照乾旱 人口 -{drop}")
    return notes


def _event_chance(state, row) -> int:
    chance = int(row["chance_bp"])
    season = _season_id(state)
    if season:
        chance += season_event_delta(season, str(row["id"]))
    return max(0, chance)


def _roll_event(state, event_id: str) -> Optional[object]:
    row = island_event(event_id)
    if row is None:
        return None
    if int(state.turn) < int(row["min_turn"]):
        return None
    if state.land_count() < int(row["min_land"]):
        return None
    rng = _rng(state, f"event:{event_id}")
    if rng.randrange(10000) >= _event_chance(state, row):
        return None
    return row


def _meteor_targets(state) -> List[Coord]:
    return [(i, j) for i in range(state.size) for j in range(state.size)]


def _apply_meteor(state, row) -> List[str]:
    notes: List[str] = []
    rng = _rng(state, "meteor-hit")
    hits = 0
    keep = int(row["keep_land"])
    chain_bp = int(row["chain_bp"])
    chain_max = max(1, int(row["chain_max"]))
    while hits < chain_max:
        targets = _meteor_targets(state)
        if not targets:
            break
        i, j = targets[rng.randrange(len(targets))]
        cell = state.cell(i, j)
        land_now = state.land_count()
        from .model import LAND_TERRAINS

        if cell.terrain in LAND_TERRAINS and land_now <= keep:
            notes.append(f"隕石落入近海，島嶼保住陸地 ({i},{j})")
        else:
            prev = cell.terrain
            _sink_sea(state, i, j, notes, "隕石")
            notes.append(f"隕石！{prev}→海 ({i},{j})")
        hits += 1
        if hits >= chain_max or rng.randrange(10000) >= chain_bp:
            break
    return notes


def _apply_giant_meteor(state, row) -> List[str]:
    notes: List[str] = []
    rng = _rng(state, "giant-meteor-hit")
    land = [
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.is_land(i, j)
    ]
    if not land:
        return notes
    ci, cj = land[rng.randrange(len(land))]
    keep = int(row["keep_land"])
    from .model import LAND_TERRAINS

    if state.land_count() <= keep:
        notes.append(f"巨大隕石擦過外海 ({ci},{cj})")
        return notes
    _sink_sea(state, ci, cj, notes, "巨大隕石")
    notes.append(f"巨大隕石！爆心→海 ({ci},{cj})")
    ring1 = set(neighbors(ci, cj, state.size))
    ring2 = set()
    for ni, nj in ring1:
        for oi, oj in neighbors(ni, nj, state.size):
            if (oi, oj) != (ci, cj) and (oi, oj) not in ring1:
                ring2.add((oi, oj))
    for i, j in sorted(ring1):
        if state.land_count() <= keep and state.cell(i, j).terrain in LAND_TERRAINS:
            continue
        _to_shallow(state, i, j, notes, "巨大隕石")
        notes.append(f"巨大隕石！鄰格→淺灘 ({i},{j})")
    for i, j in sorted(ring2):
        _raze_land(state, i, j, "giant_meteor", notes, "巨大隕石")
    return notes


def _apply_subsidence(state, row) -> List[str]:
    notes: List[str] = []
    rng = _rng(state, "subsidence-hit")
    keep = int(row["keep_land"])
    coastal = [
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.is_land(i, j) and state._sea_neighbor_count(i, j) > 0
    ]
    rng.shuffle(coastal)
    sunk = 0
    limit = 3 + max(0, state.land_count() - int(row["min_land"])) // 8
    for i, j in coastal:
        if sunk >= limit or state.land_count() <= keep:
            break
        _to_shallow(state, i, j, notes, "地盤沈下")
        notes.append(f"地盤沈下！臨海陸地→淺灘 ({i},{j})")
        sunk += 1
    shallows = [
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.cell(i, j).terrain == "shallow"
    ]
    rng.shuffle(shallows)
    drowned = 0
    for i, j in shallows:
        if drowned >= max(1, sunk):
            break
        if not any(
            state.cell(ni, nj).terrain == "sea" for ni, nj in neighbors(i, j, state.size)
        ):
            continue
        _sink_sea(state, i, j, notes, "地盤沈下")
        notes.append(f"地盤沈下！淺灘→海 ({i},{j})")
        drowned += 1
    if not notes:
        notes.append("地盤沈下，海岸沒有再退")
    return notes


def _grant_funds(state, row, rng) -> int:
    lo = int(row["funds_min"])
    hi = max(lo, int(row["funds_max"]))
    gain = lo if hi <= lo else rng.randint(lo, hi)
    state.funds += gain
    return gain


def apply_terrain_events(state) -> List[str]:
    """Meteors, subsidence, treasure, and ore after the old map disasters."""
    notes: List[str] = []
    if events_silenced():
        return notes
    meteor = _roll_event(state, "meteor")
    if meteor is not None:
        notes.extend(_apply_meteor(state, meteor))
    giant = _roll_event(state, "giant_meteor")
    if giant is not None:
        notes.extend(_apply_giant_meteor(state, giant))
    sink = _roll_event(state, "subsidence")
    if sink is not None:
        notes.extend(_apply_subsidence(state, sink))
    treasure = _roll_event(state, "buried_treasure")
    if treasure is not None:
        gain = _grant_funds(state, treasure, _rng(state, "treasure-amount"))
        notes.append(f"埋藏金 資金 +{gain}")
    vein = _roll_event(state, "ore_vein")
    if vein is not None:
        mountains = state.terrain_count("mountain") + state.terrain_count("onsen_mountain")
        quarries = state.building_count("quarry")
        if mountains or quarries:
            gain = _grant_funds(state, vein, _rng(state, "ore-amount"))
            notes.append(f"礦脈發現 資金 +{gain}")
    notes.extend(_apply_sea_events(state))
    return notes


def _has_port(state) -> bool:
    return state.building_count("harbor") > 0 or state.building_count("shipyard") > 0


def _apply_sea_events(state) -> List[str]:
    """Treasure ships, pirates, and a good catch, only on a harbour island."""
    notes: List[str] = []
    ship = _roll_event(state, "treasure_ship")
    if ship is not None and _has_port(state):
        gain = _grant_funds(state, ship, _rng(state, "treasure-ship"))
        notes.append(f"寶船靠岸 資金 +{gain}")
    pirate = _roll_event(state, "pirate_raid")
    if pirate is not None and state.building_count("harbor") > 0:
        rng = _rng(state, "pirate-raid")
        lo = int(pirate["funds_min"])
        hi = max(lo, int(pirate["funds_max"]))
        want_funds = lo if hi <= lo else rng.randint(lo, hi)
        lost_funds = state.take_funds(want_funds)
        want_food = max(0, constant_int("pirate_raid_food", 0))
        lost_food = min(want_food, max(0, int(state.food)))
        state.food = int(state.food) - lost_food
        if lost_funds or lost_food:
            notes.append(f"海賊掠奪 資金 -{lost_funds}、糧食 -{lost_food}")
    catch = _roll_event(state, "good_catch")
    if catch is not None and (
        _has_port(state) or state.building_count("aquafarm") > 0
    ):
        rng = _rng(state, "good-catch")
        lo = int(catch["funds_min"])
        hi = max(lo, int(catch["funds_max"]))
        gain = lo if hi <= lo else rng.randint(lo, hi)
        if gain:
            state.food = int(state.food) + gain
            notes.append(f"豐漁 糧食 +{gain}")
    harvest = _roll_event(state, "good_harvest")
    farms = state.building_count("farm")
    if harvest is not None and farms > 0:
        rng = _rng(state, "good-harvest")
        lo = int(harvest["funds_min"])
        hi = max(lo, int(harvest["funds_max"]))
        per = lo if hi <= lo else rng.randint(lo, hi)
        gain = per * farms
        if gain:
            state.food = int(state.food) + gain
            notes.append(f"豐作 糧食 +{gain}")
    movers = _roll_event(state, "immigrants")
    if movers is not None and int(state.food) > int(state.population):
        rng = _rng(state, "immigrants")
        lo = int(movers["funds_min"])
        hi = max(lo, int(movers["funds_max"]))
        gain = lo if hi <= lo else rng.randint(lo, hi)
        if gain:
            state.population = int(state.population) + gain
            notes.append(f"移住希望 人口 +{gain}")
    boom = _roll_event(state, "tourism_boom")
    sights = (
        state.building_count("airport")
        + state.building_count("hotel")
        + state.building_count("amusement_park")
        + state.building_count("casino")
    )
    if boom is not None and sights > 0:
        gain = _grant_funds(state, boom, _rng(state, "tourism-boom"))
        notes.append(f"觀光熱潮 資金 +{gain}")
    return notes


def apply_famine_ruin(state) -> List[str]:
    """Classic food-shortage damage: farms, factories, bases may fall."""
    notes: List[str] = []
    if events_silenced():
        return notes
    row = island_event("famine_ruin")
    if row is None:
        return notes
    rng = _rng(state, "famine-ruin")
    if rng.randrange(10000) >= int(row["chance_bp"]):
        return notes
    hit = 0
    for i in range(state.size):
        for j in range(state.size):
            cell = state.cell(i, j)
            if cell.building not in FAMINE_TARGETS:
                continue
            if rng.randrange(4) != 0:
                continue
            _raze_land(state, i, j, "famine_ruin", notes, "飢荒毀損")
            hit += 1
    if hit:
        notes.append(f"飢荒毀損 {hit} 處設施")
    return notes


def apply_friendly_trade(state) -> List[str]:
    """Friendly neighbours swap food for funds when the home island has a harbor."""
    notes: List[str] = []
    if events_silenced():
        return notes
    if str(getattr(state, "island_id", "") or "") != "home":
        return notes
    if getattr(state, "_skip_archipelago", False):
        return notes
    if state.building_count("harbor") <= 0 and state.building_count("shipyard") <= 0:
        return notes
    need = constant_int("friendly_trade_min_relation", 40)
    chance = constant_int("friendly_trade_chance_bp", 0)
    food_lot = constant_int("friendly_trade_food", 0)
    funds_gain = constant_int("friendly_trade_funds", 0)
    if chance <= 0 or food_lot <= 0 or funds_gain <= 0:
        return notes
    relations = dict(getattr(state, "relations", None) or {})
    names = getattr(state, "neighbors", None) or {}
    rng = _rng(state, "friendly-trade")
    for nid, score in sorted(relations.items()):
        if int(score) < need:
            continue
        if rng.randrange(10000) >= chance:
            continue
        if int(state.food) < food_lot:
            continue
        state.food -= food_lot
        state.funds += funds_gain
        snap = names.get(nid) if isinstance(names, dict) else None
        label = nid
        if isinstance(snap, dict) and snap.get("name"):
            label = str(snap["name"])
        notes.append(
            f"友好貿易：與{label}交換 糧食 -{food_lot}、資金 +{funds_gain}"
        )
    return notes
