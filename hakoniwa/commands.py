"""Hourly command autonomy.

Each settled hour the island decides and runs the same actions the player
can still trigger with shortcuts: research, construction, terrain, removal,
missiles, waiting, defense self-destruct, trade, bank transfers, buying
food, attract, and rocket launch. Friendly island trade is not part of this.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from .autonomy import turn_rng
from .model import (
    BANK_TRANSFER_LOT,
    BUILDINGS,
    COST_AFFOREST,
    COST_ATTRACT,
    COST_BANK,
    COST_DEFENSE,
    COST_EXCAVATE,
    COST_LANDFILL,
    COST_LEVEL,
    COST_MISSILE,
    COST_RAISE,
    DEFENSE_RADIUS,
    FOOD_EXPORT_LOT,
    PLACEABLE_BUILDINGS,
    RESEARCH_DRONE,
    RESEARCH_GREENHOUSE,
    RESEARCH_LURE,
    food_buy_cost,
)

# Keep enough liquid cash for late policy buildings (spawn min_funds is
# about 2200–3600). Deposit only the surplus above that band.
FUNDS_RESERVE = 2400
FOOD_BUY_BELOW = 180
FOOD_EXPORT_ABOVE = 9000
BANK_DEPOSIT_ABOVE = 7200
BANK_WITHDRAW_BELOW = 280
ATTRACT_FUNDS_MIN = 4800


def _cash(state) -> int:
    if hasattr(state, "spendable_funds"):
        return int(state.spendable_funds())
    return max(0, int(state.funds))


def _can_spend(state, cost: int, reserve: int = FUNDS_RESERVE) -> bool:
    return _cash(state) >= int(cost) + int(reserve)


def _delta_note(label: str, funds_before: int, food_before: int, state) -> str:
    bits = [label]
    funds_delta = int(state.funds) - int(funds_before)
    food_delta = int(state.food) - int(food_before)
    if funds_delta:
        bits.append(f"資金 {funds_delta:+d}")
    if food_delta:
        bits.append(f"糧食 {food_delta:+d}")
    return "自主：" + "、".join(bits)


def _first_cell(state, pred) -> Optional[Tuple[int, int]]:
    for i in range(state.size):
        for j in range(state.size):
            if pred(i, j):
                return i, j
    return None


def _empty_grass(state) -> Optional[Tuple[int, int]]:
    return _first_cell(
        state,
        lambda i, j: state.cell(i, j).terrain == "grass"
        and state.cell(i, j).building is None
        and state.monster_at(i, j) is None,
    )


def _empty_grass_count(state) -> int:
    return sum(
        1
        for i in range(state.size)
        for j in range(state.size)
        if state.cell(i, j).terrain == "grass"
        and state.cell(i, j).building is None
        and state.monster_at(i, j) is None
    )


def _try_buy_food(state) -> str:
    if not state.can_buy_food():
        return ""
    if int(state.food) >= FOOD_BUY_BELOW:
        return ""
    cost = food_buy_cost(1)
    if not _can_spend(state, cost, reserve=40):
        return ""
    funds_before, food_before = state.funds, state.food
    if state.buy_food(1) != "ok":
        return ""
    return _delta_note("超市買糧", funds_before, food_before, state)


def _try_withdraw(state) -> str:
    if not state.can_bank_transfer():
        return ""
    if int(state.funds) >= BANK_WITHDRAW_BELOW:
        return ""
    if int(state.bank_deposit) < BANK_TRANSFER_LOT:
        return ""
    funds_before, food_before = state.funds, state.food
    if state.withdraw_funds(BANK_TRANSFER_LOT) != "ok":
        return ""
    return _delta_note("銀行提款", funds_before, food_before, state)


def _try_attract(state) -> str:
    if state.attract_pending:
        return ""
    if int(state.food) < 120 or int(state.population) >= 18000:
        return ""
    if int(state.funds) < ATTRACT_FUNDS_MIN:
        return ""
    if int(state.turn) % 8 != 0:
        return ""
    if not _can_spend(state, COST_ATTRACT):
        return ""
    funds_before, food_before = state.funds, state.food
    if state.attract_population() != "ok":
        return ""
    return _delta_note("誘致活動", funds_before, food_before, state)


def _monster_near_defense(state) -> Optional[Tuple[int, int]]:
    defenses = [
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.cell(i, j).building == "defense"
    ]
    if not defenses or not state.monsters:
        return None
    for i, j in defenses:
        for ni, nj in state.cells_within(i, j, DEFENSE_RADIUS):
            if state.monster_at(ni, nj) is not None:
                return i, j
    return None


def _try_defense_blast(state) -> str:
    spot = _monster_near_defense(state)
    if spot is None:
        return ""
    if not _can_spend(state, COST_DEFENSE, reserve=80):
        return ""
    funds_before, food_before = state.funds, state.food
    if state.detonate_defense(*spot) != "ok":
        return ""
    return _delta_note(f"防衛自爆 ({spot[0]},{spot[1]})", funds_before, food_before, state)


def _weather_blocks_missiles(state) -> bool:
    """Thunder or snow from the last settled hour keeps missiles grounded."""
    weather = str(getattr(state, "weather", "") or "")
    return weather in ("thunder", "snow")


def _try_missile_or_wait(state) -> List[str]:
    notes: List[str] = []
    if _weather_blocks_missiles(state):
        if state.monsters and state.wait_monster() == "ok":
            notes.append("自主：雷雪停射，觀望怪獸")
        elif state.monsters:
            notes.append("自主：雷雪停射")
        return notes
    if not state.monsters:
        decoy = _first_cell(
            state, lambda i, j: state.cell(i, j).building == "decoy"
        )
        if decoy is None:
            return notes
        cost = state.missile_cost() if hasattr(state, "missile_cost") else COST_MISSILE
        if not _can_spend(state, cost, reserve=40):
            return notes
        funds_before, food_before = state.funds, state.food
        if state.fire_missile(*decoy) == "ok":
            notes.append(
                _delta_note(
                    f"飛彈拆紙糊 ({decoy[0]},{decoy[1]})",
                    funds_before,
                    food_before,
                    state,
                )
            )
        return notes

    target = state.monsters[0]
    from .monster_cost import monster_hardened

    if monster_hardened(target.kind, int(state.turn)):
        if state.wait_monster() == "ok":
            notes.append("自主：硬化觀望")
        return notes
    cost = state.missile_cost() if hasattr(state, "missile_cost") else COST_MISSILE
    if _can_spend(state, cost, reserve=40):
        funds_before, food_before = state.funds, state.food
        if state.fire_missile(target.i, target.j) == "ok":
            notes.append(
                _delta_note(
                    f"發射飛彈 ({target.i},{target.j})",
                    funds_before,
                    food_before,
                    state,
                )
            )
            return notes
    if state.wait_monster() == "ok":
        notes.append("自主：觀望怪獸")
    return notes


def run_open_commands(state) -> List[str]:
    """Actions that should land before this hour's meals and monster moves."""
    notes: List[str] = []
    for step in (_try_withdraw, _try_buy_food, _try_attract, _try_defense_blast):
        note = step(state)
        if note:
            notes.append(note)
    notes.extend(_try_missile_or_wait(state))
    return notes


def _research_ready(state, key: str) -> bool:
    return state.research_status(key) == "可研發"


def _try_research(state) -> str:
    order = (RESEARCH_DRONE, RESEARCH_GREENHOUSE, RESEARCH_LURE)
    for key in order:
        if not _research_ready(state, key):
            continue
        cost = 0
        food_cost = 0
        if key == RESEARCH_DRONE:
            cost = 1000
        elif key == RESEARCH_GREENHOUSE:
            cost = 800
            food_cost = 300
        if not _can_spend(state, cost, reserve=200):
            continue
        if int(state.food) < food_cost + 80:
            continue
        funds_before, food_before = state.funds, state.food
        result = state.start_research(key)
        if not result.startswith("研發中") and result != "已解鎖":
            continue
        labels = {
            RESEARCH_DRONE: "無人機",
            RESEARCH_GREENHOUSE: "溫室",
            RESEARCH_LURE: "誘捕",
        }
        return _delta_note(f"研發{labels[key]}", funds_before, food_before, state)
    return ""


def _build_priorities(state) -> List[str]:
    wanted = []
    if state.building_count("farm") < 1:
        wanted.append("farm")
    # Factory labor starts after the farm. Wait until spare people exist.
    if state.building_count("factory") < 1 and int(state.population) >= 1100:
        wanted.append("factory")
    if not state.has_bank() and int(state.funds) >= COST_BANK + FUNDS_RESERVE:
        wanted.append("bank")
    if not state.has_supermarket() and int(state.funds) >= 300 + FUNDS_RESERVE:
        wanted.append("supermarket")
    if not state.has_harbor() and not state.has_shipyard():
        wanted.append("harbor")
    if state.building_count("defense") < 1 and (
        state.monsters or int(state.turn) >= 4
    ):
        wanted.append("defense")
    if state.terrain_count("mountain") + state.terrain_count("onsen_mountain") > 0:
        if state.building_count("quarry") < 1:
            wanted.append("quarry")
    if state.building_count("park") < 1 and int(state.turn) >= 6:
        wanted.append("park")
    if not state.has_rocket_base() and int(state.funds) >= 2000 + 5000:
        wanted.append("rocket_base")
    return [kind for kind in wanted if kind in PLACEABLE_BUILDINGS]


def _place_kind(state, kind: str) -> str:
    cost = int(BUILDINGS[kind]["cost"])
    # Cheap early works keep a small cushion; expensive ones wait until the
    # island can still afford a late policy building afterwards.
    reserve = 80 if cost <= 300 else FUNDS_RESERVE
    if cost and not _can_spend(state, cost, reserve=reserve):
        return ""
    cell = None
    if kind == "quarry":
        cell = _first_cell(
            state, lambda i, j: state.can_place_building(i, j, kind)
        )
    elif kind in ("harbor", "shipyard", "breakwater"):
        cell = _first_cell(
            state, lambda i, j: state.can_place_building(i, j, kind)
        )
    else:
        grass = _empty_grass(state)
        if grass and state.can_place_building(grass[0], grass[1], kind):
            cell = grass
        else:
            cell = _first_cell(
                state, lambda i, j: state.can_place_building(i, j, kind)
            )
    if cell is None:
        return ""
    funds_before, food_before = state.funds, state.food
    if state.place_building(cell[0], cell[1], kind) != "ok":
        return ""
    placed = state.cell(cell[0], cell[1])
    # Same survival rule as policy buildings: disasters wound them, they stay.
    placed.policy_spawn = True
    label = str(BUILDINGS[kind]["label"])
    return _delta_note(
        f"建設{label} ({cell[0]},{cell[1]})", funds_before, food_before, state
    )


def _try_build(state) -> str:
    for kind in _build_priorities(state):
        note = _place_kind(state, kind)
        if note:
            return note
    return ""


def _try_level_for_space(state) -> str:
    if _empty_grass_count(state) >= 4:
        return ""
    if not _can_spend(state, COST_LEVEL, reserve=40):
        return ""
    spot = _first_cell(
        state,
        lambda i, j: state.can_level(i, j)
        and state.cell(i, j).building is None
        and state.cell(i, j).terrain in ("dirt", "crater"),
    )
    if spot is None:
        return ""
    funds_before, food_before = state.funds, state.food
    if state.level_land(*spot) != "ok":
        return ""
    return _delta_note(f"整地 ({spot[0]},{spot[1]})", funds_before, food_before, state)


def _try_landfill(state) -> str:
    if state.land_count() >= 18 and _empty_grass(state) is not None:
        return ""
    if _empty_grass(state) is not None and state.land_count() >= 10:
        return ""
    if not _can_spend(state, COST_LANDFILL):
        return ""
    spot = _first_cell(
        state,
        lambda i, j: state.can_landfill(i, j) and state.cell(i, j).terrain == "shallow",
    )
    if spot is None:
        spot = _first_cell(state, lambda i, j: state.can_landfill(i, j))
    if spot is None:
        return ""
    funds_before, food_before = state.funds, state.food
    if state.landfill(*spot) != "ok":
        return ""
    return _delta_note(f"填海 ({spot[0]},{spot[1]})", funds_before, food_before, state)


def _try_afforest(state) -> str:
    forests = state.terrain_count("forest")
    if forests >= 2:
        return ""
    if not _can_spend(state, COST_AFFOREST):
        return ""
    # Leave empty grass so policy spawn still has a plot.
    grass = [
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.can_afforest(i, j)
    ]
    if len(grass) < 6:
        return ""
    rng = turn_rng(int(state.sim_seed), int(state.turn), "afforest")
    spot = grass[rng.randrange(len(grass))]
    funds_before, food_before = state.funds, state.food
    if state.afforest(*spot) != "ok":
        return ""
    return _delta_note(f"植林 ({spot[0]},{spot[1]})", funds_before, food_before, state)


def _try_raise_mountain(state) -> str:
    if state.terrain_count("mountain") + state.terrain_count("onsen_mountain") > 0:
        return ""
    if int(state.turn) < 5:
        return ""
    if not _can_spend(state, COST_RAISE):
        return ""
    grass = [
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.can_raise_mountain(i, j)
    ]
    if len(grass) < 6:
        return ""
    spot = grass[-1]
    funds_before, food_before = state.funds, state.food
    if state.raise_mountain(*spot) != "ok":
        return ""
    return _delta_note(f"造山 ({spot[0]},{spot[1]})", funds_before, food_before, state)


def _try_harvest(state) -> str:
    if int(state.funds) >= 220:
        return ""
    spot = _first_cell(state, lambda i, j: state.can_harvest(i, j))
    if spot is None:
        return ""
    funds_before, food_before = state.funds, state.food
    if state.harvest(*spot) != "ok":
        return ""
    return _delta_note(f"伐採 ({spot[0]},{spot[1]})", funds_before, food_before, state)


def _try_excavate(state) -> str:
    if state.terrain_count("oilfield") > 0:
        return ""
    if int(state.turn) < 8 or int(state.turn) % 6 != 0:
        return ""
    if not _can_spend(state, COST_EXCAVATE, reserve=5600):
        return ""
    spot = _first_cell(
        state,
        lambda i, j: state.can_excavate(i, j) and state.cell(i, j).terrain == "sea",
    )
    if spot is None:
        return ""
    funds_before, food_before = state.funds, state.food
    if state.excavate(*spot) != "ok":
        return ""
    return _delta_note(f"掘削 ({spot[0]},{spot[1]})", funds_before, food_before, state)


def _try_terrain(state) -> str:
    for step in (
        _try_level_for_space,
        _try_harvest,
        _try_landfill,
        _try_raise_mountain,
        _try_afforest,
        _try_excavate,
    ):
        note = step(state)
        if note:
            return note
    return ""


def _try_remove(state) -> str:
    # Paper decoys that survived a quiet hour are cleared so a real defense
    # can go down later. Settlements and working buildings stay.
    spot = _first_cell(
        state,
        lambda i, j: state.cell(i, j).building == "decoy"
        and not state.cell(i, j).policy_spawn
        and state.monster_at(i, j) is None,
    )
    if spot is None:
        return ""
    funds_before, food_before = state.funds, state.food
    if state.remove_building(*spot) != "ok":
        return ""
    return _delta_note(
        f"移除紙糊 ({spot[0]},{spot[1]})", funds_before, food_before, state
    )


def _try_export(state) -> str:
    if not state.can_trade_export():
        return ""
    if int(state.food) < FOOD_EXPORT_ABOVE:
        return ""
    # Keep a food cushion so a farm advisor still finishes the week ahead.
    if int(state.food) - FOOD_EXPORT_LOT < FOOD_EXPORT_ABOVE:
        return ""
    if int(state.food) < FOOD_EXPORT_LOT:
        return ""
    funds_before, food_before = state.funds, state.food
    if state.export_food(1) != "ok":
        return ""
    return _delta_note("貿易輸出", funds_before, food_before, state)


def _try_deposit(state) -> str:
    if not state.can_bank_transfer():
        return ""
    if int(state.funds) < BANK_DEPOSIT_ABOVE:
        return ""
    if int(state.funds) - BANK_TRANSFER_LOT < FUNDS_RESERVE:
        return ""
    funds_before, food_before = state.funds, state.food
    if state.deposit_funds(BANK_TRANSFER_LOT) != "ok":
        return ""
    return _delta_note("銀行存款", funds_before, food_before, state)


def _try_rocket(state) -> str:
    if not state.has_rocket_base() or state.has_satellite():
        return ""
    cost = state.rocket_launch_cost()
    if not _can_spend(state, cost, reserve=5000):
        return ""
    funds_before, food_before = state.funds, state.food
    if state.launch_rocket() != "ok":
        return ""
    return _delta_note("發射火箭", funds_before, food_before, state)


def run_close_commands(state) -> List[str]:
    """Actions after this hour's research countdown and before policy spawn."""
    notes: List[str] = []
    for step in (
        _try_research,
        _try_remove,
        _try_terrain,
        _try_build,
        _try_export,
        _try_deposit,
        _try_rocket,
    ):
        note = step(state)
        if note:
            notes.append(note)
    return notes
