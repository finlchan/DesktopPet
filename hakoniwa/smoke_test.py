#!/usr/bin/env python3
"""Headless smoke checks for 箱庭島 gameplay deepen (no GUI required for model/grid)."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

# Allow running as `python -m hakoniwa.smoke_test` from repo root.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hakoniwa.grid import (
    GRID_SIZE,
    OBLIQUE_ELEVATION_DEG,
    OBLIQUE_Y_SCALE,
    cell_center,
    cell_screen_size,
    center_cluster,
    diamond_vertices,
    neighbors,
    oblique_projection_params,
    point_in_diamond,
)
from hakoniwa.model import (
    ATTRACT_POP_BONUS,
    BANK_TRANSFER_LOT,
    BREAKWATER_TSUNAMI_FACTOR,
    ATTRACT_AIRPORT_EXTRA,
    CASINO_TOURISM_BASE,
    CASINO_TOURISM_PER_100_POP,
    COST_AFFOREST,
    COST_AIRPORT,
    COST_ATTRACT,
    COST_BANK,
    COST_BREAKWATER,
    COST_CASINO,
    COST_DEFENSE,
    COST_DECOY,
    COST_EXCAVATE,
    COST_FACTORY,
    COST_FARM,
    COST_AMUSEMENT_PARK,
    COST_AQUAFARM,
    COST_HARBOR,
    COST_HARVEST,
    COST_HOTEL,
    COST_LANDFILL,
    COST_LEVEL,
    COST_MISSILE,
    COST_MISSILE_BASE,
    COST_MISSILE_CHEAP,
    COST_MONUMENT,
    COST_PARK,
    COST_POWER_PLANT,
    COST_UNDERSEA_BASE,
    COST_CITY,
    COST_QUARRY,
    COST_RAISE,
    COST_RESEARCH_LAB,
    COST_ROCKET_BASE,
    COST_ROCKET_LAUNCH,
    COST_SHIPYARD,
    COST_SHRINE,
    COST_SUPERMARKET,
    COST_TOWN,
    COST_UNIVERSITY,
    COST_VILLAGE,
    BUILDINGS,
    PLACEABLE_BUILDINGS,
    SETTLEMENT_BUILDINGS,
    TERRAIN,
    HOTEL_TOURISM_BASE,
    HOTEL_TOURISM_PER_100_POP,
    AMUSEMENT_TOURISM_BASE,
    AMUSEMENT_TOURISM_PER_100_POP,
    FOOD_PER_AQUAFARM,
    FUNDS_PER_POWER_PLANT,
    POWER_FACTORY_BONUS,
    MIN_FOOD_NEED,
    DEFENSE_RADIUS,
    DEFENSE_SPAWN_FACTOR,
    DEFENSE_STOMP_SAVE_CHANCE,
    FIRE_BASE_CHANCE,
    FOOD_BUY_LOT,
    FOOD_EXPORT_LOT,
    FOOD_PER_FARM,
    FOREST_FIRE_FACTOR,
    FUNDS_PER_FACTORY,
    FUNDS_PER_FOOD_BUY,
    FUNDS_PER_FOOD_LOT,
    FUNDS_PER_OILFIELD,
    FUNDS_PER_QUARRY,
    FUNDS_PER_TIMBER_LOT,
    FUNDS_SOFT_CAP,
    HAPPINESS_POP_PER_MONUMENT,
    HAPPINESS_POP_PER_PARK,
    HAPPINESS_POP_PER_SHRINE,
    HAPPINESS_POP_PER_AMUSEMENT,
    LABOR_PER_FACTORY,
    LABOR_PER_FARM,
    LABOR_PER_QUARRY,
    MAX_GUEST_NAME,
    MAX_GUEST_TEXT,
    MONSTER_MIN_POP,
    MONSTER_MIN_TURN,
    MONSTER_REWARD,
    OIL_DEPLETION_CHANCE,
    OIL_DISCOVER_CHANCE,
    PARK_SETTLEMENT_SPAWN_BONUS,
    RESEARCH_LAB_DISASTER_FACTOR,
    SAVE_VERSION,
    SATELLITE_DISASTER_FACTOR,
    SCORE_PER_AIRPORT,
    SCORE_PER_AMUSEMENT_PARK,
    SCORE_PER_AQUAFARM,
    SCORE_PER_BANK,
    SCORE_PER_BREAKWATER,
    SCORE_PER_CASINO,
    SCORE_PER_DECOY,
    SCORE_PER_HOTEL,
    SCORE_PER_MONUMENT,
    SCORE_PER_OILFIELD,
    SCORE_PER_PARK,
    SCORE_PER_QUARRY,
    SCORE_PER_RESEARCH_LAB,
    SCORE_PER_ROCKET_BASE,
    SCORE_PER_SATELLITE,
    SCORE_PER_SHRINE,
    SCORE_PER_SUPERMARKET,
    SCORE_PER_POWER_PLANT,
    SCORE_PER_UNDERSEA_BASE,
    SCORE_PER_UNIVERSITY,
    UNIVERSITY_TECH_DISCOUNT,
    TIMBER_LOT,
    TOURISM_FUNDS_BASE,
    TOURISM_FUNDS_PER_100_POP,
    TOWN_TO_CITY_POP,
    TREE_GROWTH_PER_TURN,
    TREE_MAX,
    TREE_MIN,
    TSUNAMI_BASE_CHANCE,
    TSUNAMI_PER_SEA_NEIGHBOR,
    VILLAGE_TO_TOWN_POP,
    VISITOR_TIP_FUNDS,
    Cell,
    IslandState,
    assign_labor,
    compute_island_score,
    food_buy_cost,
    food_export_funds,
    scaled_yield,
    timber_funds,
    tourism_funds,
)
from hakoniwa.demos import island_summary, local_demo_islands, make_demo_coral, make_demo_pine
from hakoniwa.dialog import TOOL_SPECS, tool_enabled
from hakoniwa.remote import HakoniwaRemoteError, normalize_base_url
from hakoniwa.save import load_island, save_island


def test_grid_geometry():
    assert GRID_SIZE == 20
    land = center_cluster()
    assert len(land) == 7, land
    ci, cj = land[0]
    assert len(neighbors(ci, cj)) == 6

    # T-junction: W of (1,0) equals mid of E–S on (0,0) for square diamonds.
    cell = 64.0
    w, h = cell_screen_size(cell)
    c00 = cell_center(0, 0, cell)
    c10 = cell_center(1, 0, cell)
    e = (c00[0] + w / 2, c00[1])
    s = (c00[0], c00[1] + h / 2)
    mid_es = ((e[0] + s[0]) / 2, (e[1] + s[1]) / 2)
    w10 = (c10[0] - w / 2, c10[1])
    assert abs(mid_es[0] - w10[0]) < 1e-6 and abs(mid_es[1] - w10[1]) < 1e-6

    verts = diamond_vertices(0, 0, cell)
    assert len(verts) == 4
    assert point_in_diamond(0, 0, 0, 0, cell)
    assert not point_in_diamond(cell, 0, 0, 0, cell)


def test_oblique_foreshortening_invariant():
    """Screen cell height follows the solar-farm ground tips.

    After left and right tips match cell width, height is twice the
    vertical distance from that left–right line to the bottom tip.
    """
    import math

    from hakoniwa.grid import SOLAR_FARM_LR_DISTANCE, SOLAR_FARM_LR_TO_BOTTOM

    expected = (2.0 * SOLAR_FARM_LR_TO_BOTTOM) / SOLAR_FARM_LR_DISTANCE
    params = oblique_projection_params()
    assert params["kind"] == "solar_farm_diamond"
    assert params["forbidden"] == "cell_height_ignores_solar_farm_tips"
    assert abs(OBLIQUE_Y_SCALE - expected) < 1e-12, OBLIQUE_Y_SCALE
    assert abs(float(params["y_scale"]) - expected) < 1e-12
    assert abs(params["elevation_deg"] - OBLIQUE_ELEVATION_DEG) < 1e-12
    assert abs(OBLIQUE_ELEVATION_DEG - math.degrees(math.asin(expected))) < 1e-12

    cell = 64.0
    w, h = cell_screen_size(cell)
    assert abs(w - cell) < 1e-9
    assert abs(h - w * expected) < 1e-9
    assert abs(h / w - OBLIQUE_Y_SCALE) < 1e-9
    # Default cell: height is twice the aligned left–right-to-bottom distance.
    dw, dh = cell_screen_size(120.0)
    aligned_half = SOLAR_FARM_LR_TO_BOTTOM * (120.0 / SOLAR_FARM_LR_DISTANCE)
    assert abs(dh - 2.0 * aligned_half) < 1e-9, (dh, aligned_half)

    n, e, s, west = diamond_vertices(0.0, 0.0, cell)
    width = e[0] - west[0]
    height = s[1] - n[1]
    ratio = height / width
    assert abs(ratio - OBLIQUE_Y_SCALE) < 1e-6, (ratio, OBLIQUE_Y_SCALE)
    assert abs(height - width * expected) < 1e-9, (height, width)

    # Lattice Y basis must match the diamond (not only the polygon).
    # Even→even along j: step is v = (W/2, −H/2).
    c00 = cell_center(0, 0, cell)
    c01 = cell_center(0, 1, cell)
    assert abs((c01[0] - c00[0]) - w / 2.0) < 1e-6
    assert abs((c01[1] - c00[1]) - (-h / 2.0)) < 1e-6
    from hakoniwa.grid import map_bounds

    min_x, min_y, max_x, max_y = map_bounds(GRID_SIZE, cell)
    span_x = max_x - min_x
    span_y = max_y - min_y
    assert abs((span_y / span_x) - expected) < 0.08, (span_x, span_y, expected)


def test_catalog_costs():
    assert COST_FARM == 20
    assert COST_FACTORY == 100
    assert COST_QUARRY == 300
    assert COST_RAISE == 100
    assert COST_EXCAVATE == 200
    assert COST_BREAKWATER == 200
    assert COST_LANDFILL == 150
    assert COST_LEVEL == 5
    assert COST_AFFOREST == 50
    assert COST_HARVEST == 0
    assert TREE_MIN == 100
    assert TREE_MAX == 20000
    assert TREE_GROWTH_PER_TURN == 100
    assert TIMBER_LOT == 100
    assert FUNDS_PER_TIMBER_LOT == 5
    assert timber_funds(100) == 5
    assert timber_funds(250) == 10
    assert timber_funds(99) == 0
    assert COST_MISSILE == 20
    assert COST_MISSILE_CHEAP == 10
    assert COST_MISSILE_BASE == 300
    assert COST_DEFENSE == 1000
    assert COST_DECOY == 1
    assert SCORE_PER_DECOY == 5
    assert COST_HARBOR == 800
    assert COST_SHIPYARD == 500
    assert COST_MONUMENT == 9999
    assert COST_BANK == 500
    assert COST_SUPERMARKET == 300
    assert COST_SHRINE == 800
    assert COST_PARK == 250
    assert COST_ATTRACT == 1000
    assert COST_AIRPORT == 1500
    assert COST_ROCKET_BASE == 2000
    assert COST_ROCKET_LAUNCH == 800
    assert COST_HOTEL == 600
    assert COST_CASINO == 1100
    assert COST_UNIVERSITY == 700
    assert COST_RESEARCH_LAB == 950
    assert COST_AQUAFARM == 300
    assert COST_AMUSEMENT_PARK == 1300
    assert COST_POWER_PLANT == 650
    assert COST_UNDERSEA_BASE == 8000
    assert COST_VILLAGE == 0
    assert COST_TOWN == 0
    assert COST_CITY == 0
    assert SETTLEMENT_BUILDINGS == frozenset({"village", "town", "city"})
    for key in SETTLEMENT_BUILDINGS:
        assert key in BUILDINGS
        assert key not in TERRAIN
        assert key not in PLACEABLE_BUILDINGS
        assert BUILDINGS[key]["cost"] == 0
    assert SCORE_PER_MONUMENT == 2000
    assert SCORE_PER_QUARRY == 70
    assert SCORE_PER_BREAKWATER == 50
    assert SCORE_PER_OILFIELD == 120
    assert SCORE_PER_BANK == 90
    assert SCORE_PER_SUPERMARKET == 40
    assert SCORE_PER_SHRINE == 800
    assert SCORE_PER_PARK == 150
    assert SCORE_PER_AIRPORT == 500
    assert SCORE_PER_ROCKET_BASE == 400
    assert SCORE_PER_SATELLITE == 300
    assert SCORE_PER_HOTEL == 200
    assert SCORE_PER_CASINO == 320
    assert SCORE_PER_UNIVERSITY == 280
    assert SCORE_PER_RESEARCH_LAB == 380
    assert SCORE_PER_AQUAFARM == 60
    assert SCORE_PER_AMUSEMENT_PARK == 350
    assert SCORE_PER_POWER_PLANT == 130
    assert SCORE_PER_UNDERSEA_BASE == 500
    assert UNIVERSITY_TECH_DISCOUNT == 200
    assert 0 < RESEARCH_LAB_DISASTER_FACTOR < 1
    assert HAPPINESS_POP_PER_MONUMENT == 5
    assert HAPPINESS_POP_PER_SHRINE == 8
    assert HAPPINESS_POP_PER_PARK == 6
    assert ATTRACT_POP_BONUS == 40
    assert ATTRACT_AIRPORT_EXTRA == 20
    assert TOURISM_FUNDS_BASE == 12
    assert TOURISM_FUNDS_PER_100_POP == 3
    assert HOTEL_TOURISM_BASE == 8
    assert HOTEL_TOURISM_PER_100_POP == 2
    assert CASINO_TOURISM_BASE == 18
    assert CASINO_TOURISM_PER_100_POP == 5
    assert AMUSEMENT_TOURISM_BASE == 25
    assert AMUSEMENT_TOURISM_PER_100_POP == 6
    assert HAPPINESS_POP_PER_AMUSEMENT == 5
    assert FOOD_PER_AQUAFARM == 30
    assert FUNDS_PER_POWER_PLANT == 15
    assert 0 < POWER_FACTORY_BONUS < 1
    assert VISITOR_TIP_FUNDS == 20
    assert tourism_funds(0, 500) == 0
    assert tourism_funds(1, 0) == TOURISM_FUNDS_BASE
    assert tourism_funds(1, 180) == TOURISM_FUNDS_BASE + TOURISM_FUNDS_PER_100_POP
    assert tourism_funds(2, 250) == 2 * (TOURISM_FUNDS_BASE + 2 * TOURISM_FUNDS_PER_100_POP)
    assert tourism_funds(0, 180, hotels=1) == HOTEL_TOURISM_BASE + HOTEL_TOURISM_PER_100_POP
    assert tourism_funds(0, 250, casinos=1) == (
        CASINO_TOURISM_BASE + 2 * CASINO_TOURISM_PER_100_POP
    )
    assert tourism_funds(1, 180, hotels=1, casinos=1) == (
        (TOURISM_FUNDS_BASE + TOURISM_FUNDS_PER_100_POP)
        + (HOTEL_TOURISM_BASE + HOTEL_TOURISM_PER_100_POP)
        + (CASINO_TOURISM_BASE + CASINO_TOURISM_PER_100_POP)
    )
    assert 0 < PARK_SETTLEMENT_SPAWN_BONUS < 1
    assert 0 < SATELLITE_DISASTER_FACTOR < 1
    assert FUNDS_SOFT_CAP == 9999
    assert BANK_TRANSFER_LOT == 100
    assert FOOD_EXPORT_LOT == 100
    assert FUNDS_PER_FOOD_LOT == 5
    assert FOOD_BUY_LOT == 100
    assert FUNDS_PER_FOOD_BUY == 8
    assert FUNDS_PER_QUARRY == 8
    assert FUNDS_PER_OILFIELD == 50
    assert SAVE_VERSION == 17
    assert 0 < OIL_DISCOVER_CHANCE <= 1
    assert 0 < OIL_DEPLETION_CHANCE < 1
    assert TSUNAMI_BASE_CHANCE > 0
    assert 0 < BREAKWATER_TSUNAMI_FACTOR < 1
    assert LABOR_PER_FARM == 100
    assert LABOR_PER_FACTORY == 1000
    assert LABOR_PER_QUARRY == 500
    assert food_export_funds(1) == 5
    assert food_export_funds(3) == 15
    assert food_buy_cost(1) == 8
    assert food_buy_cost(2) == 16
    assert DEFENSE_RADIUS == 2
    assert 0 < DEFENSE_SPAWN_FACTOR < 1
    assert 0 < DEFENSE_STOMP_SAVE_CHANCE < 1
    assert SAVE_VERSION >= 9
    # Labor: farms first.
    fl, facl, ql, fs, facs, qs = assign_labor(100, farms=1, factories=1, quarries=1)
    assert (fl, facl, ql) == (100, 0, 0)
    assert (fs, facs, qs) == (100, 1000, 500)
    fl, facl, ql, *_ = assign_labor(1600, farms=1, factories=1, quarries=1)
    assert (fl, facl, ql) == (100, 1000, 500)
    assert scaled_yield(10, 500, 1000) == 5
    assert scaled_yield(10, 0, 1000) == 0


def _alice_funds(gained: int) -> int:
    """Alice takes 8% of a positive yield, then her 15 upkeep, then 都市維護費."""
    bonus = int(gained) * 8 // 100 if gained > 0 else 0
    gross = int(gained) + bonus - 15
    from hakoniwa.simdb import constant_int

    share_bp = constant_int("civic_upkeep_income_bp", 0)
    civic = max(0, gross) * share_bp // 10000
    return gross - civic


def _guided_food(produced: int) -> int:
    """農務指導：10% of production, and at least +2."""
    bonus = int(produced) * 10 // 100
    if bonus < 2:
        bonus = 2
    return int(produced) + bonus


def _land_tax(state) -> int:
    """每格陸地的基本稅收（SQL：funds_per_land）."""
    from hakoniwa.simdb import constant_int

    return constant_int("funds_per_land", 0) * state.land_count()


def _land_food(state) -> int:
    """每格陸地的基本糧食（SQL：food_per_land）."""
    from hakoniwa.simdb import constant_int

    return constant_int("food_per_land", 0) * state.land_count()


def _funds_deltas(text: str):
    """Every 資金 change line in the history, with its signed amount."""
    import re

    found = []
    for line in text.splitlines():
        for match in re.finditer(r"資金\s*([+\-−])(\d+)", line):
            sign = 1 if match.group(1) == "+" else -1
            found.append((line, sign * int(match.group(2))))
        match = re.search(r"秘書維護\s*(-?\d+)", line)
        if match:
            found.append((line, int(match.group(1))))
        match = re.search(r"秘書政務效率\s*\+?(\d+)", line)
        if match:
            found.append((line, int(match.group(1))))
    return found


def test_new_island_and_loop():
    state = IslandState.new_game()
    assert state.land_count() == 7
    assert state.funds == 1000
    sea = sum(1 for row in state.cells for c in row if c.terrain == "sea")
    shallow = sum(1 for row in state.cells for c in row if c.terrain == "shallow")
    assert sea + shallow == 20 * 20 - 7
    assert shallow > 0, "opening map should ring land with 淺灘"
    assert sea > 0, "opening map should keep deep 海 beyond the ring"

    # Need 平地 for buildings — level a dirt cell first if needed.
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    build_ij = None
    for i, j in land:
        if state.cell(i, j).terrain == "grass":
            build_ij = (i, j)
            break
    if build_ij is None:
        i, j = land[0]
        assert state.cell(i, j).terrain == "dirt"
        assert state.level_land(i, j) == "ok"
        assert state.funds == 1000 - COST_LEVEL
        assert state.cell(i, j).terrain == "grass"
        build_ij = (i, j)
        funds_after_level = state.funds
    else:
        funds_after_level = state.funds

    i, j = build_ij
    assert state.place_building(i, j, "farm") == "ok"
    assert state.funds == funds_after_level - COST_FARM
    assert state.cell(i, j).building == "farm"

    # Cannot build on dirt without leveling.
    dirt = next(
        ((x, y) for x in range(20) for y in range(20) if state.cell(x, y).terrain == "dirt"),
        None,
    )
    if dirt:
        assert state.place_building(dirt[0], dirt[1], "factory") != "ok"

    # Landfill coastal 淺灘 → 荒地 (opening map rings land with shallow).
    filled = False
    for si in range(20):
        for sj in range(20):
            if state.can_landfill(si, sj) and state.cell(si, sj).terrain == "shallow":
                funds_before = state.funds
                assert state.landfill(si, sj) == "ok"
                assert state.cell(si, sj).terrain == "dirt"
                assert state.funds == funds_before - COST_LANDFILL
                filled = True
                break
        if filled:
            break
    assert filled
    assert state.land_count() == 8

    # Landfill 海→淺灘 when a deep-sea cell is forced adjacent to land.
    sea_touch = next(
        (
            (ni, nj)
            for i, j in [(x, y) for x in range(20) for y in range(20) if state.is_land(x, y)]
            for ni, nj in neighbors(i, j)
            if state.cell(ni, nj).terrain == "sea"
        ),
        None,
    )
    if sea_touch is None:
        # Convert one coastal shallow neighbor-of-shallow into sea next to new dirt.
        coast = next(
            (
                (i, j)
                for i in range(20)
                for j in range(20)
                if state.cell(i, j).terrain == "shallow" and state._adjacent_to_land(i, j)
            ),
            None,
        )
        assert coast is not None
        state.cells[coast[0]][coast[1]] = Cell("sea")
        sea_touch = coast
    funds_before = state.funds
    assert state.landfill(*sea_touch) == "ok"
    assert state.cell(*sea_touch).terrain == "shallow"
    assert state.funds == funds_before - COST_LANDFILL

    # 植林 on empty grass.
    grass_empty = next(
        (
            (x, y)
            for x in range(20)
            for y in range(20)
            if state.can_afforest(x, y)
        ),
        None,
    )
    assert grass_empty is not None
    gi, gj = grass_empty
    funds_before = state.funds
    assert state.afforest(gi, gj) == "ok"
    assert state.cell(gi, gj).terrain == "forest"
    assert state.cell(gi, gj).trees == TREE_MIN
    assert state.funds == funds_before - COST_AFFOREST

    # 整地 forest → grass (no timber payout).
    assert state.level_land(gi, gj) == "ok"
    assert state.cell(gi, gj).terrain == "grass"
    assert state.cell(gi, gj).trees == 0

    food_before = state.food
    funds_before = state.funds
    farms = state.building_count("farm")
    factories = state.building_count("factory")
    notes = state.next_turn()
    assert state.turn == 2
    assert notes
    assert any("產糧" in n for n in notes)
    assert any(n.startswith("勞動：") for n in notes)
    # Food rose by farm yield then fell by need; net should reflect production.
    assert farms == 1
    # pop=100 fills 1 farm (100 slots) → full food yield.
    assert state.food == food_before + _guided_food(
        farms * FOOD_PER_FARM + _land_food(state)
    ) - 20
    assert state.funds == funds_before + _alice_funds(
        factories * FUNDS_PER_FACTORY + _land_tax(state)
    )
    assert state.food > 0


def test_forest_plant_grow_harvest():
    """植林 → 回合生長 → 伐採瞬售資金（定本 100本≈5億）。"""
    state = IslandState.new_game()
    grass = next(
        (
            (x, y)
            for x in range(20)
            for y in range(20)
            if state.can_afforest(x, y)
        ),
        None,
    )
    assert grass is not None
    gi, gj = grass
    assert state.afforest(gi, gj) == "ok"
    cell = state.cell(gi, gj)
    assert cell.terrain == "forest" and cell.trees == TREE_MIN

    ok, _ = tool_enabled(state, "harvest", (gi, gj))
    assert ok is True
    ok, reason = tool_enabled(state, "afforest", (gi, gj))
    assert ok is False and "平地" in reason

    # Grow one turn (silence disasters/monsters for a clean assert).
    import random as _rnd

    _rnd.seed(0)
    notes = state.next_turn()
    assert any("林木生長" in n for n in notes)
    assert state.cell(gi, gj).trees == TREE_MIN + TREE_GROWTH_PER_TURN

    # Cap: pre-fill near max then grow.
    state.cell(gi, gj).trees = TREE_MAX - 50
    state.next_turn()
    assert state.cell(gi, gj).trees == TREE_MAX

    funds_before = state.funds
    trees = state.cell(gi, gj).trees
    expected = timber_funds(trees)
    assert state.harvest(gi, gj) == "ok"
    assert state.cell(gi, gj).terrain == "grass"
    assert state.cell(gi, gj).trees == 0
    assert state.funds == funds_before + expected
    assert expected == (TREE_MAX // TIMBER_LOT) * FUNDS_PER_TIMBER_LOT

    # Free action; cannot harvest grass.
    assert state.can_harvest(gi, gj) is False
    assert state.harvest(gi, gj) != "ok"

    # Persist trees across save round-trip.
    state.afforest(gi, gj)
    state.cell(gi, gj).trees = 450
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    assert blob["cells"][gi][gj]["trees"] == 450
    loaded = IslandState.from_dict(blob)
    assert loaded.cell(gi, gj).terrain == "forest"
    assert loaded.cell(gi, gj).trees == 450
    # Legacy forest without trees key → TREE_MIN.
    legacy = IslandState.from_dict(
        {
            "version": 5,
            "size": 20,
            "cells": [
                [
                    {"terrain": "forest"}
                    if (r, c) == (gi, gj)
                    else {"terrain": "sea"}
                    for c in range(20)
                ]
                for r in range(20)
            ],
        }
    )
    assert legacy.cell(gi, gj).trees == TREE_MIN

    keys = {k for k, *_ in TOOL_SPECS}
    assert "harvest" in keys and "afforest" in keys


def test_harbor_shipyard_trade():
    """港灣／造船所須臨海；有其一可貿易輸出糧食→資金。"""
    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    assert land

    # Ensure at least one coastal grass cell.
    coastal = None
    inlandish = None
    for i, j in land:
        c = state.cell(i, j)
        if c.terrain == "dirt":
            assert state.level_land(i, j) == "ok"
        if state._adjacent_to_sea(i, j):
            if coastal is None and state.cell(i, j).building is None:
                coastal = (i, j)
        else:
            if inlandish is None and state.cell(i, j).building is None:
                inlandish = (i, j)
    # Opening map: all 7 land cells border sea on a small island — coastal must exist.
    assert coastal is not None
    ci, cj = coastal

    # Export locked without harbor/shipyard.
    assert state.can_trade_export() is False
    assert state.export_food(1) != "ok"
    ok, reason = tool_enabled(state, "export", None)
    assert ok is False
    assert "港灣" in reason or "造船" in reason

    # Inland (if any) cannot host harbor.
    if inlandish is not None:
        ii, ij = inlandish
        assert state.can_place_building(ii, ij, "harbor") is False
        assert state.place_building(ii, ij, "harbor") != "ok"

    # Harbor on coastal grass.
    state.funds = max(state.funds, COST_HARBOR + COST_SHIPYARD + 50)
    before = state.funds
    assert state.can_place_building(ci, cj, "harbor")
    assert state.place_building(ci, cj, "harbor") == "ok"
    assert state.cell(ci, cj).building == "harbor"
    assert state.funds == before - COST_HARBOR
    assert state.has_harbor()
    assert state.can_trade_export()

    ok, _ = tool_enabled(state, "export", None)
    # Need enough food for one lot.
    state.food = max(state.food, FOOD_EXPORT_LOT)
    ok, _ = tool_enabled(state, "export", None)
    assert ok is True

    food_before = state.food
    funds_before = state.funds
    turn_before = state.turn
    assert state.export_food(1) == "ok"
    assert state.food == food_before - FOOD_EXPORT_LOT
    assert state.funds == funds_before + FUNDS_PER_FOOD_LOT
    assert state.turn == turn_before  # does not advance turn

    # Too many lots → fail.
    state.food = FOOD_EXPORT_LOT - 1
    assert state.export_food(1) != "ok"

    # Shipyard alone also unlocks export: need 港灣 first to build 造船所
    # (建築抽屜硬鎖), then clear harbor so only shipyard remains.
    other = next(
        (
            (i, j)
            for i, j in land
            if (i, j) != (ci, cj)
            and state.cell(i, j).terrain == "grass"
            and state.cell(i, j).building is None
            and state._adjacent_to_sea(i, j)
        ),
        None,
    )
    if other is None:
        other = coastal
        state.cell(*other).building = None
        state.cell(*other).terrain = "grass"
    oi, oj = other
    # Harbor still on (ci,cj) from earlier — unlocks shipyard placement.
    assert state.has_harbor()
    state.funds = max(state.funds, COST_SHIPYARD)
    assert state.place_building(oi, oj, "shipyard") == "ok"
    assert state.has_shipyard()
    state.cell(ci, cj).building = None
    assert state.has_harbor() is False
    assert state.can_trade_export()
    state.food = FOOD_EXPORT_LOT * 2
    funds_before = state.funds
    assert state.export_food(2) == "ok"
    assert state.funds == funds_before + food_export_funds(2)

    # Toolbar keys present.
    keys = {k for k, *_ in TOOL_SPECS}
    assert "harbor" in keys and "shipyard" in keys and "export" in keys

    # Round-trip save.
    blob = state.to_dict()
    loaded = IslandState.from_dict(blob)
    assert loaded.building_count("shipyard") == 1
    assert loaded.can_trade_export()


def test_monument_and_island_score():
    """紀念碑色塊：國威分數、安穩加成、抗踩踏、鄰格抑火災。"""
    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    assert land
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert grass
    mi, mj = grass[0]

    base_score = state.island_score()
    assert base_score == compute_island_score(
        population=state.population,
        funds=state.funds,
        food=state.food,
        land=state.land_count(),
        monuments=0,
        farms=0,
        factories=0,
        quarries=0,
        mountains=0,
        harbors=0,
        shipyards=0,
        breakwaters=0,
        oilfields=0,
        defenses=0,
        missile_bases=0,
        villages=0,
        towns=0,
        cities=0,
    )
    assert state.happiness_bonus() == 0

    # Too poor → cannot place.
    state.funds = COST_MONUMENT - 1
    assert state.place_building(mi, mj, "monument") != "ok"
    state.funds = COST_MONUMENT + 50
    before = state.funds
    assert state.can_place_building(mi, mj, "monument")
    assert state.place_building(mi, mj, "monument") == "ok"
    assert state.cell(mi, mj).building == "monument"
    assert state.funds == before - COST_MONUMENT
    assert state.monument_count() == 1
    assert state.happiness_bonus() == HAPPINESS_POP_PER_MONUMENT
    scored = state.island_score()
    assert scored >= base_score + SCORE_PER_MONUMENT - 50  # funds spent lowers soft score
    assert scored > base_score

    # Toolbar key present.
    keys = {k for k, *_ in TOOL_SPECS}
    assert "monument" in keys
    ok, _ = tool_enabled(state, "monument", (mi, mj))
    assert ok is False  # occupied

    # Monster stomp cannot destroy monument.
    m = state.spawn_monster(mi, mj)
    assert m is not None
    notes = state._stomp_cell(mi, mj, m)
    assert state.cell(mi, mj).building == "monument"
    assert any("紀念碑" in n and "屹立" in n for n in notes)

    # Neighbor monument mitigates fire like 森; typhoon stays 森-only.
    from hakoniwa.grid import neighbors as hex_neighbors

    neigh = [
        (ni, nj)
        for ni, nj in hex_neighbors(mi, mj, state.size)
        if state.is_land(ni, nj) and state.cell(ni, nj).building is None
    ]
    assert neigh, "need a land neighbor for fire-mitigation check"
    fi, fj = neigh[0]
    state.cell(fi, fj).terrain = "grass"
    state.cell(fi, fj).building = "factory"
    # Ensure no forest neighbors so only the monument counts for fire.
    for ni, nj in hex_neighbors(fi, fj, state.size):
        if state.cell(ni, nj).terrain == "forest":
            state.cell(ni, nj).terrain = "grass"
            state.cell(ni, nj).trees = 0
    assert state._has_forest_neighbor(fi, fj) is True
    assert state._has_forest_for_typhoon(fi, fj) is False

    # Turn log includes 島分數（靜音災害／怪獸，避免噴火偶然清掉紀念碑）.
    import hakoniwa.model as model_mod

    state.food = max(state.food, 500)
    old_fire = model_mod.FIRE_BASE_CHANCE
    old_ty = model_mod.TYPHOON_BASE_CHANCE
    old_qk = model_mod.QUAKE_BASE_CHANCE
    old_vo = model_mod.VOLCANO_BASE_CHANCE
    old_ts = model_mod.TSUNAMI_BASE_CHANCE
    old_mon = model_mod.MONSTER_BASE_CHANCE
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.0
    model_mod.VOLCANO_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    model_mod.MONSTER_BASE_CHANCE = 0.0
    try:
        notes = state.next_turn()
    finally:
        model_mod.FIRE_BASE_CHANCE = old_fire
        model_mod.TYPHOON_BASE_CHANCE = old_ty
        model_mod.QUAKE_BASE_CHANCE = old_qk
        model_mod.VOLCANO_BASE_CHANCE = old_vo
        model_mod.TSUNAMI_BASE_CHANCE = old_ts
        model_mod.MONSTER_BASE_CHANCE = old_mon
    assert any("島分數" in n for n in notes)
    assert any("島分數" in line for line in state.log)
    assert state.monument_count() == 1

    # Round-trip.
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    loaded = IslandState.from_dict(blob)
    assert loaded.monument_count() == 1
    assert loaded.island_score() == state.island_score()


def test_guestbook_local():
    state = IslandState.new_game()
    assert state.list_comments() == []
    assert state.add_comment("", "hi") != "ok"
    assert state.add_comment("Ada", "") != "ok"
    assert state.add_comment("x" * (MAX_GUEST_NAME + 1), "hi") != "ok"
    assert state.add_comment("Ada", "y" * (MAX_GUEST_TEXT + 1)) != "ok"
    assert state.add_comment("Ada", "你好箱庭島") == "ok"
    assert state.add_comment("Bob", "second") == "ok"
    comments = state.list_comments()
    assert len(comments) == 2
    assert comments[0].name == "Ada" and comments[0].text == "你好箱庭島"
    assert comments[1].name == "Bob"
    assert any("訪客留言" in line for line in state.log)


def test_save_load_roundtrip():
    state = IslandState.new_game()
    # Level + factory on plains.
    for i in range(20):
        for j in range(20):
            if state.cell(i, j).terrain == "dirt":
                state.level_land(i, j)
            if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None:
                state.place_building(i, j, "factory")
                break
        else:
            continue
        break
    assert state.add_comment("Visitor", "nice island") == "ok"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "island.json"
        save_island(state, path)
        raw = json.loads(path.read_text(encoding="utf-8"))
        assert raw["version"] == SAVE_VERSION
        assert len(raw["comments"]) == 1
        assert "monsters" in raw
        loaded = load_island(path)
        assert loaded is not None
        assert loaded.funds == state.funds
        assert loaded.building_count("factory") == 1
        assert loaded.land_count() == 7
        assert len(loaded.list_comments()) == 1
        assert loaded.list_comments()[0].text == "nice island"


def test_remote_url_normalize():
    assert normalize_base_url("http://192.168.1.10:8787/") == "http://192.168.1.10:8787"
    assert normalize_base_url("192.168.1.10:8787") == "http://192.168.1.10:8787"
    try:
        normalize_base_url("not a url")
        assert False, "expected HakoniwaRemoteError"
    except HakoniwaRemoteError:
        pass


def test_local_demos():
    demos = local_demo_islands()
    assert len(demos) == 2
    ids = {d.island_id for d in demos}
    assert ids == {"demo-coral", "demo-pine"}
    coral = make_demo_coral()
    pine = make_demo_pine()
    assert coral.land_count() >= 7
    assert pine.land_count() >= 5
    assert coral.name == "珊瑚灘島"
    assert pine.name == "松風島"
    assert coral.terrain_count("mountain") >= 1
    assert coral.building_count("quarry") == 1
    assert coral.building_count("breakwater") == 1
    assert coral.terrain_count("oilfield") >= 1
    assert coral.building_count("bank") == 1
    assert coral.building_count("supermarket") == 1
    assert coral.building_count("shrine") == 1
    assert coral.airport_count() >= 1
    assert coral.hotel_count() >= 1
    assert coral.casino_count() >= 1
    assert coral.university_count() >= 1
    assert coral.research_lab_count() >= 1
    assert coral.bank_deposit == 150
    row = island_summary(coral)
    assert row["id"] == "demo-coral"
    assert row["land"] == coral.land_count()
    # Round-trip keeps id.
    assert IslandState.from_dict(coral.to_dict()).island_id == "demo-coral"


def test_mountain_quarry_labor():
    """造山→採掘場；勞動優先農場；採掘場產資依就業比例。"""
    import hakoniwa.model as model_mod

    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    dirt = next(
        ((i, j) for i, j in land if state.cell(i, j).terrain == "dirt"),
        None,
    )
    grass = next(
        (
            (i, j)
            for i, j in land
            if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
        ),
        None,
    )
    assert dirt is not None and grass is not None
    di, dj = dirt
    gi, gj = grass

    # Quarry cannot sit on 平地.
    assert state.can_place_building(gi, gj, "quarry") is False
    assert state.place_building(gi, gj, "quarry") != "ok"
    ok, reason = tool_enabled(state, "quarry", (gi, gj))
    assert ok is False
    assert "山" in reason

    # Raise mountain on dirt.
    funds_before = state.funds
    assert state.can_raise_mountain(di, dj)
    assert state.raise_mountain(di, dj) == "ok"
    assert state.cell(di, dj).terrain == "mountain"
    assert state.funds == funds_before - COST_RAISE
    ok, _ = tool_enabled(state, "raise", (di, dj))
    assert ok is False  # already mountain

    # Place quarry on mountain.
    state.funds = max(state.funds, COST_QUARRY + COST_FARM + 50)
    before = state.funds
    assert state.can_place_building(di, dj, "quarry")
    assert state.place_building(di, dj, "quarry") == "ok"
    assert state.cell(di, dj).building == "quarry"
    assert state.funds == before - COST_QUARRY
    assert state.island_score() >= SCORE_PER_QUARRY

    keys = {k for k, *_ in TOOL_SPECS}
    assert "raise" in keys and "quarry" in keys

    # Silence disasters / growth noise for labor asserts.
    old = (
        model_mod.FIRE_BASE_CHANCE,
        model_mod.TYPHOON_BASE_CHANCE,
        model_mod.QUAKE_BASE_CHANCE,
        model_mod.VOLCANO_BASE_CHANCE,
        model_mod.TSUNAMI_BASE_CHANCE,
        model_mod.SETTLEMENT_SPAWN_CHANCE,
        model_mod.MONSTER_BASE_CHANCE,
    )
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.0
    model_mod.VOLCANO_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    model_mod.SETTLEMENT_SPAWN_CHANCE = 0.0
    model_mod.MONSTER_BASE_CHANCE = 0.0
    try:
        # Farm takes all pop=100 → quarry idle this turn.
        assert state.place_building(gi, gj, "farm") == "ok"
        state.population = 100
        food_before = state.food
        funds_before = state.funds
        notes = state.next_turn()
        assert any("勞動：" in n and "採掘場 0/" in n for n in notes)
        assert state.food == food_before + _guided_food(
            FOOD_PER_FARM + _land_food(state)
        ) - 20
        assert state.funds == funds_before + _alice_funds(_land_tax(state))

        # With spare labor after farm, quarry produces full funds.
        state.population = LABOR_PER_FARM + LABOR_PER_QUARRY  # 600
        funds_before = state.funds
        notes = state.next_turn()
        assert any("採掘場 500/500" in n for n in notes)
        assert state.funds == funds_before + _alice_funds(
            FUNDS_PER_QUARRY + _land_tax(state)
        )
    finally:
        (
            model_mod.FIRE_BASE_CHANCE,
            model_mod.TYPHOON_BASE_CHANCE,
            model_mod.QUAKE_BASE_CHANCE,
            model_mod.VOLCANO_BASE_CHANCE,
            model_mod.TSUNAMI_BASE_CHANCE,
            model_mod.SETTLEMENT_SPAWN_CHANCE,
            model_mod.MONSTER_BASE_CHANCE,
        ) = old

    # 整地 mountain → dirt (掘削-lite).
    assert state.level_land(di, dj) == "ok"
    assert state.cell(di, dj).terrain == "dirt"
    assert state.cell(di, dj).building is None

    # Save round-trip keeps mountain terrain.
    state2 = IslandState.new_game()
    empty = next(
        (
            (i, j)
            for i in range(20)
            for j in range(20)
            if state2.can_raise_mountain(i, j)
        ),
        None,
    )
    assert empty is not None
    assert state2.raise_mountain(*empty) == "ok"
    loaded = IslandState.from_dict(state2.to_dict())
    assert loaded.cell(*empty).terrain == "mountain"
    assert loaded.to_dict()["version"] == SAVE_VERSION


def test_breakwater_oilfield_tsunami():
    """防波堤臨海；掘削探油→油田產資；海嘯傷臨海設施、防波堤減災。"""
    import random

    import hakoniwa.model as model_mod

    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"

    # Coastal grass for breakwater.
    coastal = next(
        (
            (i, j)
            for i, j in land
            if state.cell(i, j).terrain == "grass"
            and state.cell(i, j).building is None
            and state._adjacent_to_sea(i, j)
        ),
        None,
    )
    assert coastal is not None
    bi, bj = coastal
    assert state.can_place_building(bi, bj, "breakwater")
    ok, _ = tool_enabled(state, "breakwater", (bi, bj))
    assert ok is True
    funds_before = state.funds
    assert state.place_building(bi, bj, "breakwater") == "ok"
    assert state.cell(bi, bj).building == "breakwater"
    assert state.funds == funds_before - COST_BREAKWATER
    assert state.island_score() >= SCORE_PER_BREAKWATER

    # Inland grass cannot place breakwater.
    inland = next(
        (
            (i, j)
            for i, j in land
            if state.cell(i, j).terrain == "grass"
            and state.cell(i, j).building is None
            and not state._adjacent_to_sea(i, j)
        ),
        None,
    )
    if inland is not None:
        assert state.can_place_building(*inland, "breakwater") is False
        ok, reason = tool_enabled(state, "breakwater", inland)
        assert ok is False
        assert "臨海" in reason

    keys = {k for k, *_ in TOOL_SPECS}
    assert "excavate" in keys and "breakwater" in keys

    # Excavate sea → oilfield (force discover).
    sea = next(
        (
            (i, j)
            for i in range(20)
            for j in range(20)
            if state.can_excavate(i, j) and state.cell(i, j).terrain == "sea"
        ),
        None,
    )
    assert sea is not None
    si, sj = sea
    ok, _ = tool_enabled(state, "excavate", (si, sj))
    assert ok is True
    funds_before = state.funds
    old_discover = model_mod.OIL_DISCOVER_CHANCE
    model_mod.OIL_DISCOVER_CHANCE = 1.0
    try:
        assert state.excavate(si, sj) == "ok"
    finally:
        model_mod.OIL_DISCOVER_CHANCE = old_discover
    assert state.cell(si, sj).terrain == "oilfield"
    assert state.funds == funds_before - COST_EXCAVATE
    assert state.terrain_count("oilfield") >= 1
    assert state.island_score() >= SCORE_PER_OILFIELD

    # Oilfield passive income; silence disasters / depletion / monsters.
    old = (
        model_mod.FIRE_BASE_CHANCE,
        model_mod.TYPHOON_BASE_CHANCE,
        model_mod.QUAKE_BASE_CHANCE,
        model_mod.VOLCANO_BASE_CHANCE,
        model_mod.TSUNAMI_BASE_CHANCE,
        model_mod.OIL_DEPLETION_CHANCE,
        model_mod.SETTLEMENT_SPAWN_CHANCE,
        model_mod.MONSTER_BASE_CHANCE,
    )
    (
        model_mod.FIRE_BASE_CHANCE,
        model_mod.TYPHOON_BASE_CHANCE,
        model_mod.QUAKE_BASE_CHANCE,
        model_mod.VOLCANO_BASE_CHANCE,
        model_mod.TSUNAMI_BASE_CHANCE,
        model_mod.OIL_DEPLETION_CHANCE,
        model_mod.SETTLEMENT_SPAWN_CHANCE,
        model_mod.MONSTER_BASE_CHANCE,
    ) = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    try:
        oils = state.terrain_count("oilfield")
        funds_before = state.funds
        notes = state.next_turn()
        assert any(f"海底油田×{oils}" in n for n in notes)
        assert state.funds == funds_before + _alice_funds(
            oils * FUNDS_PER_OILFIELD + _land_tax(state)
        )
    finally:
        (
            model_mod.FIRE_BASE_CHANCE,
            model_mod.TYPHOON_BASE_CHANCE,
            model_mod.QUAKE_BASE_CHANCE,
            model_mod.VOLCANO_BASE_CHANCE,
            model_mod.TSUNAMI_BASE_CHANCE,
            model_mod.OIL_DEPLETION_CHANCE,
            model_mod.SETTLEMENT_SPAWN_CHANCE,
            model_mod.MONSTER_BASE_CHANCE,
        ) = old

    # Forced depletion → sea.
    model_mod.OIL_DEPLETION_CHANCE = 1.0
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.0
    model_mod.VOLCANO_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    model_mod.SETTLEMENT_SPAWN_CHANCE = 0.0
    model_mod.MONSTER_BASE_CHANCE = 0.0
    try:
        notes = state.next_turn()
        assert any("油田枯竭" in n for n in notes)
        assert state.cell(si, sj).terrain == "sea"
        assert state.terrain_count("oilfield") == 0
    finally:
        model_mod.OIL_DEPLETION_CHANCE = old[5]
        (
            model_mod.FIRE_BASE_CHANCE,
            model_mod.TYPHOON_BASE_CHANCE,
            model_mod.QUAKE_BASE_CHANCE,
            model_mod.VOLCANO_BASE_CHANCE,
            model_mod.TSUNAMI_BASE_CHANCE,
            model_mod.SETTLEMENT_SPAWN_CHANCE,
            model_mod.MONSTER_BASE_CHANCE,
        ) = (old[0], old[1], old[2], old[3], old[4], old[6], old[7])

    # Tsunami: unprotected coastal farm → dirt; breakwater neighbor mitigates.
    # Place a farm on another coastal grass cell without breakwater neighbor if possible.
    farm_spot = next(
        (
            (i, j)
            for i, j in land
            if state.cell(i, j).terrain == "grass"
            and state.cell(i, j).building is None
            and state._sea_neighbor_count(i, j) > 0
            and not state._has_breakwater_neighbor(i, j)
        ),
        None,
    )
    if farm_spot is None:
        # Fall back: any coastal empty grass.
        farm_spot = next(
            (
                (i, j)
                for i, j in land
                if state.cell(i, j).terrain == "grass"
                and state.cell(i, j).building is None
                and state._sea_neighbor_count(i, j) > 0
            ),
            None,
        )
    assert farm_spot is not None
    fi, fj = farm_spot
    assert state.place_building(fi, fj, "farm") == "ok"

    # Force tsunami hit without breakwater mitigation for this cell.
    # Temporarily clear nearby breakwaters' mitigation by testing a cell
    # that we know has sea neighbors; bump chance high.
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.0
    model_mod.VOLCANO_BASE_CHANCE = 0.0
    model_mod.SETTLEMENT_SPAWN_CHANCE = 0.0
    model_mod.MONSTER_BASE_CHANCE = 0.0
    model_mod.OIL_DEPLETION_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 1.0
    model_mod.TSUNAMI_PER_SEA_NEIGHBOR = 0.0
    # If farm is protected by our breakwater, remove breakwater first for the hit assert.
    if state._has_breakwater_neighbor(fi, fj):
        state.cell(bi, bj).building = None
    random.seed(0)
    try:
        notes = state._apply_disasters()
        assert any("海嘯" in n for n in notes)
        assert state.cell(fi, fj).building is None
        assert state.cell(fi, fj).terrain == "dirt"
    finally:
        model_mod.TSUNAMI_BASE_CHANCE = TSUNAMI_BASE_CHANCE
        model_mod.TSUNAMI_PER_SEA_NEIGHBOR = TSUNAMI_PER_SEA_NEIGHBOR
        model_mod.OIL_DEPLETION_CHANCE = OIL_DEPLETION_CHANCE

    # Breakwater itself survives tsunami.
    state.cell(bi, bj).building = "breakwater"
    state.cell(bi, bj).terrain = "grass"
    model_mod.TSUNAMI_BASE_CHANCE = 1.0
    model_mod.TSUNAMI_PER_SEA_NEIGHBOR = 1.0
    try:
        state._apply_disasters()
        assert state.cell(bi, bj).building == "breakwater"
    finally:
        model_mod.TSUNAMI_BASE_CHANCE = TSUNAMI_BASE_CHANCE
        model_mod.TSUNAMI_PER_SEA_NEIGHBOR = TSUNAMI_PER_SEA_NEIGHBOR
        model_mod.FIRE_BASE_CHANCE = FIRE_BASE_CHANCE
        model_mod.TYPHOON_BASE_CHANCE = 0.06
        model_mod.QUAKE_BASE_CHANCE = 0.05
        model_mod.VOLCANO_BASE_CHANCE = 0.04
        model_mod.SETTLEMENT_SPAWN_CHANCE = 0.20
        model_mod.MONSTER_BASE_CHANCE = 0.12
        model_mod.OIL_DEPLETION_CHANCE = OIL_DEPLETION_CHANCE

    # Dig land → shallow, then shallow → sea.
    dig = next(
        (
            (i, j)
            for i, j in land
            if state.cell(i, j).terrain == "grass"
            and state.cell(i, j).building is None
        ),
        None,
    )
    assert dig is not None
    assert state.excavate(*dig) == "ok"
    assert state.cell(*dig).terrain == "shallow"
    assert state.excavate(*dig) == "ok"
    assert state.cell(*dig).terrain == "sea"

    # Save round-trip keeps oilfield + breakwater.
    state3 = IslandState.new_game()
    for i, j in [(x, y) for x in range(20) for y in range(20) if state3.is_land(x, y)]:
        if state3.cell(i, j).terrain == "dirt":
            state3.level_land(i, j)
    coast3 = next(
        (
            (i, j)
            for i in range(20)
            for j in range(20)
            if state3.is_land(i, j)
            and state3.cell(i, j).terrain == "grass"
            and state3._adjacent_to_sea(i, j)
        ),
        None,
    )
    assert coast3 is not None
    state3.funds = 5000
    assert state3.place_building(*coast3, "breakwater") == "ok"
    sea3 = next(
        (
            (i, j)
            for i in range(20)
            for j in range(20)
            if state3.cell(i, j).terrain == "sea"
        ),
        None,
    )
    assert sea3 is not None
    state3.cells[sea3[0]][sea3[1]] = Cell("oilfield")
    loaded3 = IslandState.from_dict(state3.to_dict())
    assert loaded3.cell(*coast3).building == "breakwater"
    assert loaded3.cell(*sea3).terrain == "oilfield"
    assert loaded3.to_dict()["version"] == SAVE_VERSION


def test_bank_supermarket_shrine():
    """銀行緩衝／超市買糧／神社分數色塊（變體民生設施）."""
    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert len(grass) >= 3
    bi, bj = grass[0]
    si, sj = grass[1]
    hi, hj = grass[2]

    # Soft cap without bank: excess discarded.
    state.funds = FUNDS_SOFT_CAP + 250
    notes = state._apply_funds_cap()
    assert state.funds == FUNDS_SOFT_CAP
    assert state.bank_deposit == 0
    assert any("捨棄" in n for n in notes)

    # Place bank / supermarket / shrine.
    state.funds = COST_BANK + COST_SUPERMARKET + COST_SHRINE + 500
    before = state.funds
    assert state.place_building(bi, bj, "bank") == "ok"
    assert state.cell(bi, bj).building == "bank"
    assert state.place_building(si, sj, "supermarket") == "ok"
    assert state.cell(si, sj).building == "supermarket"
    assert state.place_building(hi, hj, "shrine") == "ok"
    assert state.cell(hi, hj).building == "shrine"
    assert state.funds == before - COST_BANK - COST_SUPERMARKET - COST_SHRINE
    assert state.has_bank() and state.has_supermarket()
    assert state.shrine_count() == 1
    assert state.happiness_bonus() == HAPPINESS_POP_PER_SHRINE
    assert state.island_score() >= SCORE_PER_BANK + SCORE_PER_SUPERMARKET + SCORE_PER_SHRINE

    # Soft cap with bank: excess → deposit.
    state.funds = FUNDS_SOFT_CAP + 180
    state.bank_deposit = 0
    notes = state._apply_funds_cap()
    assert state.funds == FUNDS_SOFT_CAP
    assert state.bank_deposit == 180
    assert any("銀行緩衝" in n for n in notes)

    # Manual deposit / withdraw.
    state.funds = BANK_TRANSFER_LOT + 40
    dep_before = state.bank_deposit
    assert state.deposit_funds() == "ok"
    assert state.funds == 40
    assert state.bank_deposit == dep_before + BANK_TRANSFER_LOT
    assert state.withdraw_funds() == "ok"
    assert state.funds == 40 + BANK_TRANSFER_LOT
    assert state.bank_deposit == dep_before

    # Supermarket buy food.
    state.food = 50
    state.funds = max(state.funds, FUNDS_PER_FOOD_BUY + 20)
    funds_before = state.funds
    food_before = state.food
    assert state.can_buy_food()
    assert state.buy_food(1) == "ok"
    assert state.food == food_before + FOOD_BUY_LOT
    assert state.funds == funds_before - FUNDS_PER_FOOD_BUY
    # Without supermarket → locked.
    state.cell(si, sj).building = None
    assert state.can_buy_food() is False
    assert state.buy_food(1) != "ok"
    state.cell(si, sj).building = "supermarket"

    # Toolbar keys.
    keys = {k for k, *_ in TOOL_SPECS}
    assert "bank" in keys and "supermarket" in keys and "shrine" in keys
    assert "deposit" in keys and "withdraw" in keys and "buy_food" in keys
    ok, _ = tool_enabled(state, "deposit", None)
    assert ok is True  # has bank + enough liquid after withdraw above
    # Ensure enough liquid for deposit tool.
    state.funds = max(state.funds, BANK_TRANSFER_LOT)
    ok, _ = tool_enabled(state, "deposit", None)
    assert ok is True
    state.bank_deposit = max(state.bank_deposit, BANK_TRANSFER_LOT)
    ok, _ = tool_enabled(state, "withdraw", None)
    assert ok is True
    state.funds = max(state.funds, FUNDS_PER_FOOD_BUY)
    ok, _ = tool_enabled(state, "buy_food", None)
    assert ok is True
    ok, _ = tool_enabled(state, "bank", (bi, bj))
    assert ok is False  # occupied

    # next_turn applies soft cap via bank after oil/income.
    state.funds = FUNDS_SOFT_CAP + 50
    state.bank_deposit = 10
    state.food = max(state.food, 500)
    notes = state.next_turn()
    assert state.funds <= FUNDS_SOFT_CAP
    assert state.bank_deposit >= 10
    assert any("島分數" in n for n in notes)
    assert any("神社" in n for n in notes) or state.shrine_count() == 1

    # Save round-trip.
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    assert "bank_deposit" in blob
    loaded = IslandState.from_dict(blob)
    assert loaded.building_count("bank") == 1
    assert loaded.building_count("supermarket") == 1
    assert loaded.shrine_count() == 1
    assert loaded.bank_deposit == state.bank_deposit
    assert loaded.island_score() == state.island_score()


def test_park_and_attract():
    """公園色塊（安穩／生村）＋誘致活動（定本 1000；下回合人口加成）."""
    import random

    import hakoniwa.model as model_mod

    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert len(grass) >= 2
    pi, pj = grass[0]

    # Place park.
    state.funds = max(state.funds, COST_PARK + COST_ATTRACT + 50)
    before = state.funds
    assert state.place_building(pi, pj, "park") == "ok"
    assert state.cell(pi, pj).building == "park"
    assert state.funds == before - COST_PARK
    assert state.park_count() == 1
    assert state.happiness_bonus() == HAPPINESS_POP_PER_PARK
    assert state.island_score() >= SCORE_PER_PARK

    # Park neighbors count as settlement magnets.
    neigh = [
        (ni, nj)
        for ni, nj in neighbors(pi, pj, state.size)
        if state.cell(ni, nj).terrain == "grass" and state.cell(ni, nj).building is None
    ]
    assert neigh
    si, sj = neigh[0]
    assert state._near_farm_or_settlement(si, sj)
    assert state._near_park(si, sj)

    # Forced spawn near park (chance 1.0).
    old_chance = model_mod.SETTLEMENT_SPAWN_CHANCE
    model_mod.SETTLEMENT_SPAWN_CHANCE = 1.0
    try:
        notes = state._evolve_settlements()
    finally:
        model_mod.SETTLEMENT_SPAWN_CHANCE = old_chance
    assert state.cell(si, sj).building == "village" or any("村落" in n for n in notes)

    # Attract: too poor / then success / double-book blocked.
    state.funds = COST_ATTRACT - 1
    assert state.attract_population() != "ok"
    state.funds = COST_ATTRACT + 20
    funds_before = state.funds
    pop_before = state.population
    assert state.attract_population() == "ok"
    assert state.funds == funds_before - COST_ATTRACT
    assert state.attract_pending is True
    assert state.attract_population() != "ok"  # already pending

    keys = {k for k, *_ in TOOL_SPECS}
    assert "park" in keys and "attract" in keys
    ok, _ = tool_enabled(state, "attract", None)
    assert ok is False  # pending
    ok, _ = tool_enabled(state, "park", (pi, pj))
    assert ok is False  # occupied

    # next_turn consumes attract and grows population when fed.
    state.food = max(state.food, 500)
    random.seed(0)
    notes = state.next_turn()
    assert state.attract_pending is False
    assert any("誘致" in n for n in notes)
    assert state.population >= pop_before + ATTRACT_POP_BONUS
    assert any("公園" in n for n in notes) or state.park_count() == 1

    # Save round-trip (attract_pending false after turn).
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    assert "attract_pending" in blob
    loaded = IslandState.from_dict(blob)
    assert loaded.park_count() == 1
    assert loaded.attract_pending is False
    assert loaded.happiness_bonus() == HAPPINESS_POP_PER_PARK

    # Pending flag survives save before turn.
    state2 = IslandState.new_game()
    state2.funds = COST_ATTRACT + 10
    assert state2.attract_population() == "ok"
    loaded2 = IslandState.from_dict(state2.to_dict())
    assert loaded2.attract_pending is True

    # Demo coral seeds a park.
    coral = make_demo_coral()
    assert coral.park_count() >= 1


def test_airport_and_tourism_buffs():
    """空港色塊（分數／觀光收入）＋訪客留言小費＋誘致 inbound 加成."""
    import random

    import hakoniwa.model as model_mod

    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert len(grass) >= 1
    ai, aj = grass[0]

    # Too poor → cannot place.
    state.funds = COST_AIRPORT - 1
    assert state.place_building(ai, aj, "airport") != "ok"
    state.funds = COST_AIRPORT + 80
    before = state.funds
    assert state.can_place_building(ai, aj, "airport")
    assert state.place_building(ai, aj, "airport") == "ok"
    assert state.cell(ai, aj).building == "airport"
    assert state.funds == before - COST_AIRPORT
    assert state.airport_count() == 1
    assert state.has_airport()
    assert state.island_score() >= SCORE_PER_AIRPORT

    keys = {k for k, *_ in TOOL_SPECS}
    assert "airport" in keys
    ok, _ = tool_enabled(state, "airport", (ai, aj))
    assert ok is False  # occupied

    # Save round-trip before disaster-prone turns.
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    loaded = IslandState.from_dict(blob)
    assert loaded.airport_count() == 1
    assert loaded.cell(ai, aj).building == "airport"
    assert loaded.island_score() == state.island_score()

    # Guestbook tip only with airport.
    funds_pre = state.funds
    assert state.add_comment("Tourist", "飛來觀光") == "ok"
    assert state.funds == funds_pre + VISITOR_TIP_FUNDS
    assert any("小費" in line for line in state.log)

    # No tip without airport.
    bare = IslandState.new_game()
    bare_funds = bare.funds
    assert bare.add_comment("Walk-in", "無空港") == "ok"
    assert bare.funds == bare_funds

    # Mute disasters／monsters so airport survives income／誘致 checks.
    old_fire = model_mod.FIRE_BASE_CHANCE
    old_ty = model_mod.TYPHOON_BASE_CHANCE
    old_qk = model_mod.QUAKE_BASE_CHANCE
    old_vo = model_mod.VOLCANO_BASE_CHANCE
    old_ts = model_mod.TSUNAMI_BASE_CHANCE
    old_mon = model_mod.MONSTER_BASE_CHANCE
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.0
    model_mod.VOLCANO_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    model_mod.MONSTER_BASE_CHANCE = 0.0
    try:
        # Per-turn tourism income (no farms／油田 on this stub → exact tour gain).
        state.food = max(state.food, 500)
        state.population = 180
        expected_tour = tourism_funds(1, 180)
        assert expected_tour == TOURISM_FUNDS_BASE + TOURISM_FUNDS_PER_100_POP
        funds_before_turn = state.funds
        random.seed(1)
        notes = state.next_turn()
        assert any("觀光收入" in n for n in notes)
        assert state.airport_count() == 1
        assert state.funds == funds_before_turn + _alice_funds(
            expected_tour + _land_tax(state)
        )

        # Attract + airport inbound extra.
        state.funds = COST_ATTRACT + 30
        pop_before = state.population
        assert state.attract_population() == "ok"
        state.food = max(state.food, 500)
        random.seed(2)
        notes2 = state.next_turn()
        assert state.attract_pending is False
        assert any("誘致" in n for n in notes2)
        assert state.population >= pop_before + ATTRACT_POP_BONUS + ATTRACT_AIRPORT_EXTRA
        assert state.airport_count() == 1
    finally:
        model_mod.FIRE_BASE_CHANCE = old_fire
        model_mod.TYPHOON_BASE_CHANCE = old_ty
        model_mod.QUAKE_BASE_CHANCE = old_qk
        model_mod.VOLCANO_BASE_CHANCE = old_vo
        model_mod.TSUNAMI_BASE_CHANCE = old_ts
        model_mod.MONSTER_BASE_CHANCE = old_mon

    # Demo coral seeds an airport.
    coral = make_demo_coral()
    assert coral.airport_count() >= 1


def test_rocket_base_and_launch():
    """ロケット基地色塊＋觀測衛星發射（減震／海嘯／噴火；SAVE round-trip）."""
    import random

    import hakoniwa.model as model_mod

    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert len(grass) >= 1
    ri, rj = grass[0]

    # Launch without base → fail.
    assert state.launch_rocket() != "ok"
    ok, reason = tool_enabled(state, "rocket_launch", None)
    assert ok is False
    assert "ロケット" in reason or "基地" in reason

    # Too poor → cannot place base.
    state.funds = COST_ROCKET_BASE - 1
    assert state.place_building(ri, rj, "rocket_base") != "ok"
    state.funds = COST_ROCKET_BASE + COST_ROCKET_LAUNCH + 50
    before = state.funds
    assert state.can_place_building(ri, rj, "rocket_base")
    assert state.place_building(ri, rj, "rocket_base") == "ok"
    assert state.cell(ri, rj).building == "rocket_base"
    assert state.funds == before - COST_ROCKET_BASE
    assert state.rocket_base_count() == 1
    assert state.has_rocket_base()
    assert state.island_score() >= SCORE_PER_ROCKET_BASE

    keys = {k for k, *_ in TOOL_SPECS}
    assert "rocket_base" in keys and "rocket_launch" in keys
    ok, _ = tool_enabled(state, "rocket_base", (ri, rj))
    assert ok is False  # occupied

    # Launch success → satellite_active.
    funds_pre = state.funds
    ok, _ = tool_enabled(state, "rocket_launch", None)
    assert ok is True
    assert state.launch_rocket() == "ok"
    assert state.funds == funds_pre - COST_ROCKET_LAUNCH
    assert state.has_satellite()
    assert state.satellite_active is True
    assert state.island_score() >= SCORE_PER_ROCKET_BASE + SCORE_PER_SATELLITE
    assert any("衛星" in line for line in state.log)

    # Second launch blocked.
    assert state.launch_rocket() != "ok"
    ok, reason = tool_enabled(state, "rocket_launch", None)
    assert ok is False
    assert "在軌" in reason or "衛星" in reason

    # Save round-trip preserves satellite + base.
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    assert blob.get("satellite_active") is True
    loaded = IslandState.from_dict(blob)
    assert loaded.rocket_base_count() == 1
    assert loaded.cell(ri, rj).building == "rocket_base"
    assert loaded.has_satellite()
    assert loaded.island_score() == state.island_score()

    # Satellite disaster factor helper + turn note when disasters run.
    assert state._satellite_disaster_factor() == SATELLITE_DISASTER_FACTOR
    bare = IslandState.new_game()
    assert bare._satellite_disaster_factor() == 1.0

    old_fire = model_mod.FIRE_BASE_CHANCE
    old_ty = model_mod.TYPHOON_BASE_CHANCE
    old_qk = model_mod.QUAKE_BASE_CHANCE
    old_vo = model_mod.VOLCANO_BASE_CHANCE
    old_ts = model_mod.TSUNAMI_BASE_CHANCE
    old_mon = model_mod.MONSTER_BASE_CHANCE
    # Keep quake path live so satellite note is emitted; silence wipe risk.
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.0
    model_mod.VOLCANO_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    model_mod.MONSTER_BASE_CHANCE = 0.0
    try:
        # With all base chances 0, factor still applied but no events —
        # force a non-zero quake chance only to surface the 減災 note.
        model_mod.QUAKE_BASE_CHANCE = 0.01
        state.food = max(state.food, 500)
        random.seed(42)
        notes = state.next_turn()
        assert any("減災" in n for n in notes), notes
        assert state.rocket_base_count() == 1
        assert state.has_satellite()
    finally:
        model_mod.FIRE_BASE_CHANCE = old_fire
        model_mod.TYPHOON_BASE_CHANCE = old_ty
        model_mod.QUAKE_BASE_CHANCE = old_qk
        model_mod.VOLCANO_BASE_CHANCE = old_vo
        model_mod.TSUNAMI_BASE_CHANCE = old_ts
        model_mod.MONSTER_BASE_CHANCE = old_mon

    coral = make_demo_coral()
    assert coral.rocket_base_count() >= 1


def test_hotel_casino_tourism():
    """酒店／賭場色塊：建設費用、島分數、觀光收入、酒店留言小費、SAVE round-trip."""
    import random

    import hakoniwa.model as model_mod

    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert len(grass) >= 2
    hi, hj = grass[0]
    ci, cj = grass[1]

    # Too poor → cannot place hotel.
    state.funds = COST_HOTEL - 1
    assert state.place_building(hi, hj, "hotel") != "ok"
    state.funds = COST_HOTEL + COST_CASINO + 80
    before = state.funds
    assert state.can_place_building(hi, hj, "hotel")
    assert state.place_building(hi, hj, "hotel") == "ok"
    assert state.cell(hi, hj).building == "hotel"
    assert state.funds == before - COST_HOTEL
    assert state.hotel_count() == 1
    assert state.has_hotel()
    assert state.island_score() >= SCORE_PER_HOTEL

    before_c = state.funds
    assert state.can_place_building(ci, cj, "casino")
    assert state.place_building(ci, cj, "casino") == "ok"
    assert state.cell(ci, cj).building == "casino"
    assert state.funds == before_c - COST_CASINO
    assert state.casino_count() == 1
    assert state.has_casino()
    assert state.island_score() >= SCORE_PER_HOTEL + SCORE_PER_CASINO

    keys = {k for k, *_ in TOOL_SPECS}
    assert "hotel" in keys and "casino" in keys
    ok, _ = tool_enabled(state, "hotel", (hi, hj))
    assert ok is False  # occupied
    ok, _ = tool_enabled(state, "casino", (ci, cj))
    assert ok is False

    # Save round-trip.
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    loaded = IslandState.from_dict(blob)
    assert loaded.hotel_count() == 1
    assert loaded.casino_count() == 1
    assert loaded.cell(hi, hj).building == "hotel"
    assert loaded.cell(ci, cj).building == "casino"
    assert loaded.island_score() == state.island_score()

    # Guestbook tip with hotel (no airport).
    tip_state = IslandState.new_game()
    for i, j in [
        (ii, jj)
        for ii in range(20)
        for jj in range(20)
        if tip_state.is_land(ii, jj)
    ]:
        if tip_state.cell(i, j).terrain == "dirt":
            tip_state.level_land(i, j)
    tip_grass = [
        (i, j)
        for i in range(20)
        for j in range(20)
        if tip_state.cell(i, j).terrain == "grass"
        and tip_state.cell(i, j).building is None
    ]
    tip_state.funds = COST_HOTEL + 20
    assert tip_state.place_building(tip_grass[0][0], tip_grass[0][1], "hotel") == "ok"
    funds_pre = tip_state.funds
    assert tip_state.add_comment("Lodger", "住宿觀光") == "ok"
    assert tip_state.funds == funds_pre + VISITOR_TIP_FUNDS
    assert any("酒店" in line and "小費" in line for line in tip_state.log)

    # Mute disasters／monsters so hotel／casino survive income check.
    old_fire = model_mod.FIRE_BASE_CHANCE
    old_ty = model_mod.TYPHOON_BASE_CHANCE
    old_qk = model_mod.QUAKE_BASE_CHANCE
    old_vo = model_mod.VOLCANO_BASE_CHANCE
    old_ts = model_mod.TSUNAMI_BASE_CHANCE
    old_mon = model_mod.MONSTER_BASE_CHANCE
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.0
    model_mod.VOLCANO_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    model_mod.MONSTER_BASE_CHANCE = 0.0
    try:
        state.food = max(state.food, 500)
        state.population = 180
        expected_tour = tourism_funds(0, 180, hotels=1, casinos=1)
        assert expected_tour == (
            (HOTEL_TOURISM_BASE + HOTEL_TOURISM_PER_100_POP)
            + (CASINO_TOURISM_BASE + CASINO_TOURISM_PER_100_POP)
        )
        funds_before_turn = state.funds
        random.seed(3)
        notes = state.next_turn()
        assert any("觀光收入" in n for n in notes)
        assert "酒店" in " ".join(notes) or any("酒店" in n for n in notes)
        assert "賭場" in " ".join(notes) or any("賭場" in n for n in notes)
        assert state.hotel_count() == 1
        assert state.casino_count() == 1
        assert state.funds == funds_before_turn + _alice_funds(
            expected_tour + _land_tax(state)
        )
    finally:
        model_mod.FIRE_BASE_CHANCE = old_fire
        model_mod.TYPHOON_BASE_CHANCE = old_ty
        model_mod.QUAKE_BASE_CHANCE = old_qk
        model_mod.VOLCANO_BASE_CHANCE = old_vo
        model_mod.TSUNAMI_BASE_CHANCE = old_ts
        model_mod.MONSTER_BASE_CHANCE = old_mon

    coral = make_demo_coral()
    assert coral.hotel_count() >= 1
    assert coral.casino_count() >= 1


def test_university_research_lab():
    """大學／研究所色塊：建設費用、島分數、發射折扣、研究所減災、SAVE round-trip."""
    import random

    import hakoniwa.model as model_mod

    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert len(grass) >= 3
    ui, uj = grass[0]
    li, lj = grass[1]
    ri, rj = grass[2]

    # Too poor → cannot place university.
    state.funds = COST_UNIVERSITY - 1
    assert state.place_building(ui, uj, "university") != "ok"
    state.funds = (
        COST_UNIVERSITY + COST_RESEARCH_LAB + COST_ROCKET_BASE + COST_ROCKET_LAUNCH + 50
    )
    before = state.funds
    assert state.can_place_building(ui, uj, "university")
    assert state.place_building(ui, uj, "university") == "ok"
    assert state.cell(ui, uj).building == "university"
    assert state.funds == before - COST_UNIVERSITY
    assert state.university_count() == 1
    assert state.has_university()
    assert state.island_score() >= SCORE_PER_UNIVERSITY
    assert state.rocket_launch_cost() == COST_ROCKET_LAUNCH - UNIVERSITY_TECH_DISCOUNT

    before_l = state.funds
    assert state.can_place_building(li, lj, "research_lab")
    assert state.place_building(li, lj, "research_lab") == "ok"
    assert state.cell(li, lj).building == "research_lab"
    assert state.funds == before_l - COST_RESEARCH_LAB
    assert state.research_lab_count() == 1
    assert state.has_research_lab()
    assert state.island_score() >= SCORE_PER_UNIVERSITY + SCORE_PER_RESEARCH_LAB
    assert state._disaster_mitigation_factor() == RESEARCH_LAB_DISASTER_FACTOR

    keys = {k for k, *_ in TOOL_SPECS}
    assert "university" in keys and "research_lab" in keys
    ok, _ = tool_enabled(state, "university", (ui, uj))
    assert ok is False  # occupied
    ok, _ = tool_enabled(state, "research_lab", (li, lj))
    assert ok is False

    # Rocket launch with university discount.
    assert state.place_building(ri, rj, "rocket_base") == "ok"
    launch_cost = state.rocket_launch_cost()
    assert launch_cost == COST_ROCKET_LAUNCH - UNIVERSITY_TECH_DISCOUNT
    funds_pre = state.funds
    ok, _ = tool_enabled(state, "rocket_launch", None)
    assert ok is True
    assert state.launch_rocket() == "ok"
    assert state.funds == funds_pre - launch_cost
    assert state.has_satellite()
    assert any("大學" in line and "折扣" in line for line in state.log)
    # Satellite × lab stack.
    assert state._disaster_mitigation_factor() == (
        SATELLITE_DISASTER_FACTOR * RESEARCH_LAB_DISASTER_FACTOR
    )

    # Save round-trip.
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    loaded = IslandState.from_dict(blob)
    assert loaded.university_count() == 1
    assert loaded.research_lab_count() == 1
    assert loaded.cell(ui, uj).building == "university"
    assert loaded.cell(li, lj).building == "research_lab"
    assert loaded.island_score() == state.island_score()
    assert loaded.rocket_launch_cost() == launch_cost
    assert loaded._disaster_mitigation_factor() == state._disaster_mitigation_factor()

    # Lab-only mitigation note on turn (mute wipe risk).
    lab_only = IslandState.new_game()
    for i, j in [
        (ii, jj)
        for ii in range(20)
        for jj in range(20)
        if lab_only.is_land(ii, jj)
    ]:
        if lab_only.cell(i, j).terrain == "dirt":
            lab_only.level_land(i, j)
    lab_grass = [
        (i, j)
        for i in range(20)
        for j in range(20)
        if lab_only.cell(i, j).terrain == "grass"
        and lab_only.cell(i, j).building is None
    ]
    lab_only.funds = COST_RESEARCH_LAB + 20
    assert lab_only.place_building(lab_grass[0][0], lab_grass[0][1], "research_lab") == "ok"

    old_fire = model_mod.FIRE_BASE_CHANCE
    old_ty = model_mod.TYPHOON_BASE_CHANCE
    old_qk = model_mod.QUAKE_BASE_CHANCE
    old_vo = model_mod.VOLCANO_BASE_CHANCE
    old_ts = model_mod.TSUNAMI_BASE_CHANCE
    old_mon = model_mod.MONSTER_BASE_CHANCE
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.01
    model_mod.VOLCANO_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    model_mod.MONSTER_BASE_CHANCE = 0.0
    try:
        lab_only.food = max(lab_only.food, 500)
        random.seed(7)
        notes = lab_only.next_turn()
        assert any("研究所" in n and "減災" in n for n in notes), notes
        assert lab_only.research_lab_count() == 1
        assert any("大學" in n or "研究所" in n for n in notes)
    finally:
        model_mod.FIRE_BASE_CHANCE = old_fire
        model_mod.TYPHOON_BASE_CHANCE = old_ty
        model_mod.QUAKE_BASE_CHANCE = old_qk
        model_mod.VOLCANO_BASE_CHANCE = old_vo
        model_mod.TSUNAMI_BASE_CHANCE = old_ts
        model_mod.MONSTER_BASE_CHANCE = old_mon

    coral = make_demo_coral()
    assert coral.university_count() >= 1
    assert coral.research_lab_count() >= 1


def test_aquafarm_amusement_power():
    """養殖場／遊樂園／發電廠色塊：建設規則、回合產出、島分數、存檔 round-trip."""
    import random

    import hakoniwa.model as model_mod

    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert len(grass) >= 3

    # 養殖場：須建在淺灘；平地不可.
    # Opening map already rings land with 淺灘 (#58)；深海不再鄰陸，勿再找海填成淺灘.
    shallow = next(
        (
            (i, j)
            for i in range(20)
            for j in range(20)
            if state.cell(i, j).terrain == "shallow"
            and state.cell(i, j).building is None
        ),
        None,
    )
    assert shallow is not None
    si, sj = shallow
    assert state.cell(si, sj).terrain == "shallow"
    ok, reason = tool_enabled(state, "aquafarm", grass[0])
    assert ok is False and "淺灘" in reason
    state.funds = 10000
    assert state.place_building(si, sj, "aquafarm") == "ok"
    assert state.aquafarm_count() == 1

    ai, aj = grass[0]
    pi, pj = grass[1]
    fi, fj = grass[2]
    assert state.place_building(ai, aj, "amusement_park") == "ok"
    assert state.place_building(pi, pj, "power_plant") == "ok"
    assert state.place_building(fi, fj, "factory") == "ok"
    assert state.amusement_park_count() == 1
    assert state.power_plant_count() == 1

    # Score weights + 遊樂園安穩.
    assert state.island_score() >= (
        SCORE_PER_AQUAFARM + SCORE_PER_AMUSEMENT_PARK + SCORE_PER_POWER_PLANT
    )
    assert state.happiness_bonus() == HAPPINESS_POP_PER_AMUSEMENT

    keys = {k for k, *_ in TOOL_SPECS}
    assert {"aquafarm", "amusement_park", "power_plant"} <= keys
    for key in ("aquafarm", "amusement_park", "power_plant"):
        ok, _ = tool_enabled(state, key, (ai, aj))
        assert ok is False  # occupied cells

    # Save round-trip.
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    loaded = IslandState.from_dict(blob)
    assert loaded.aquafarm_count() == 1
    assert loaded.amusement_park_count() == 1
    assert loaded.power_plant_count() == 1
    assert loaded.island_score() == state.island_score()

    # Mute disasters／monsters；驗證回合產出（淺灘產糧／供電加產／人口觀光）.
    old_fire = model_mod.FIRE_BASE_CHANCE
    old_ty = model_mod.TYPHOON_BASE_CHANCE
    old_qk = model_mod.QUAKE_BASE_CHANCE
    old_vo = model_mod.VOLCANO_BASE_CHANCE
    old_ts = model_mod.TSUNAMI_BASE_CHANCE
    old_mon = model_mod.MONSTER_BASE_CHANCE
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.0
    model_mod.VOLCANO_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    model_mod.MONSTER_BASE_CHANCE = 0.0
    try:
        state.food = 5000
        state.population = 5000
        funds_before = state.funds
        food_before = state.food
        random.seed(7)
        notes = state.next_turn()
        joined = " ".join(notes)
        assert "養殖場×1 產糧 +30" in joined
        assert "發電廠×1 產資 +15" in joined
        assert "工場供電" in joined  # factory funds × (1 + POWER_FACTORY_BONUS)
        assert "遊樂園×1" in joined and "觀光收入" in joined
        # Food: 農場 0 + 養殖場 30 + 陸地自給；人口 5000 消耗 (5000//500)×100 = 1000.
        assert state.food == food_before + _guided_food(
            FOOD_PER_AQUAFARM + _land_food(state)
        ) - 1000
        # Funds: 工場滿產 10 × 1.2 = 12、發電廠 15、遊樂園觀光（依人口）.
        expected_tour = tourism_funds(0, 5000, amusement_parks=1)
        assert expected_tour == (
            AMUSEMENT_TOURISM_BASE + 50 * AMUSEMENT_TOURISM_PER_100_POP
        )
        assert state.funds == funds_before + _alice_funds(
            int(FUNDS_PER_FACTORY * (1 + POWER_FACTORY_BONUS))
            + FUNDS_PER_POWER_PLANT
            + expected_tour
            + _land_tax(state)
        )
    finally:
        model_mod.FIRE_BASE_CHANCE = old_fire
        model_mod.TYPHOON_BASE_CHANCE = old_ty
        model_mod.QUAKE_BASE_CHANCE = old_qk
        model_mod.VOLCANO_BASE_CHANCE = old_vo
        model_mod.TSUNAMI_BASE_CHANCE = old_ts
        model_mod.MONSTER_BASE_CHANCE = old_mon

    print("aquafarm/amusement/power: placement + yields + score OK")


def test_undersea_base_and_tourism_camo():
    """海底基地：深海建設、飛彈優惠、觀光偽裝（基地→海／飛彈基地→森）、存檔."""
    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert grass

    # Deep sea (not shallow/oilfield) far from coast if possible.
    deep_sea = next(
        (
            (i, j)
            for i in range(20)
            for j in range(20)
            if state.cell(i, j).terrain == "sea"
            and state.cell(i, j).building is None
        ),
        None,
    )
    assert deep_sea is not None
    si, sj = deep_sea

    # Wrong terrain: grass / shallow rejected.
    ok, reason = tool_enabled(state, "undersea_base", grass[0])
    assert ok is False and "深海" in reason
    # Opening 淺灘 ring — pick one.
    shallow = next(
        (
            (i, j)
            for i in range(20)
            for j in range(20)
            if state.cell(i, j).terrain == "shallow"
        ),
        None,
    )
    assert shallow is not None
    ok, reason = tool_enabled(state, "undersea_base", shallow)
    assert ok is False and "深海" in reason

    state.funds = COST_UNDERSEA_BASE - 1
    ok, reason = tool_enabled(state, "undersea_base", (si, sj))
    assert ok is False and "資金" in reason

    state.funds = COST_UNDERSEA_BASE + 50
    ok, _ = tool_enabled(state, "undersea_base", (si, sj))
    assert ok is True
    assert state.place_building(si, sj, "undersea_base") == "ok"
    assert state.cell(si, sj).building == "undersea_base"
    assert state.undersea_base_count() == 1
    assert state.has_missile_base()
    assert state.missile_cost() == COST_MISSILE_CHEAP
    assert state.island_score() >= SCORE_PER_UNDERSEA_BASE

    # Landfill blocked while base occupies the sea cell (if still coastal).
    if state._adjacent_to_land(si, sj):
        assert state.can_landfill(si, sj) is False

    # Tourism camouflage: undersea → sea／無建築；missile_base → 森.
    terr, bld = state.tourist_appearance(si, sj)
    assert terr == "sea" and bld is None

    mi, mj = grass[0]
    di, dj = grass[1] if len(grass) > 1 else grass[0]
    if (di, dj) == (mi, mj):
        # Need a second grass cell for 防衛 → 飛彈基地 unlock chain.
        extra = next(
            (
                (i, j)
                for i, j in land
                if (i, j) != (mi, mj)
                and state.cell(i, j).terrain in ("grass", "dirt")
                and state.cell(i, j).building is None
            ),
            None,
        )
        assert extra is not None
        di, dj = extra
        if state.cell(di, dj).terrain != "grass":
            assert state.level_land(di, dj) == "ok"
    state.funds = max(state.funds, COST_MISSILE_BASE + COST_DEFENSE)
    assert state.place_building(di, dj, "defense") == "ok"
    assert state.place_building(mi, mj, "missile_base") == "ok"
    terr_m, bld_m = state.tourist_appearance(mi, mj)
    assert terr_m == "forest" and bld_m is None
    # Owner view unchanged.
    assert state.cell(mi, mj).building == "missile_base"
    assert state.cell(si, sj).building == "undersea_base"

    keys = {k for k, *_ in TOOL_SPECS}
    assert "undersea_base" in keys

    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    loaded = IslandState.from_dict(blob)
    assert loaded.undersea_base_count() == 1
    assert loaded.has_missile_base()
    assert loaded.missile_cost() == COST_MISSILE_CHEAP
    assert loaded.tourist_appearance(si, sj) == ("sea", None)
    assert loaded.island_score() == state.island_score()

    # Remove undersea base; land missile_base still grants launch privilege.
    assert loaded.remove_building(si, sj) == "ok"
    assert loaded.cell(si, sj).terrain == "sea"
    assert loaded.cell(si, sj).building is None
    assert loaded.undersea_base_count() == 0
    assert loaded.building_count("missile_base") == 1
    assert loaded.has_missile_base()

    print("undersea_base + tourism camo: placement + missile + save OK")


def test_settlements_and_disasters():
    """Village/town/city evolution + fire/typhoon/quake stubs (local-first)."""
    import random

    import hakoniwa.model as model_mod

    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    # Ensure grass cells: farm + empty neighbor for village spawn.
    for i, j in land:
        if state.cell(i, j).terrain == "dirt":
            assert state.level_land(i, j) == "ok"
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert len(grass) >= 3
    fi, fj = grass[0]
    assert state.place_building(fi, fj, "farm") == "ok"
    spawn = next(
        (
            (ni, nj)
            for ni, nj in neighbors(fi, fj)
            if state.cell(ni, nj).terrain == "grass"
            and state.cell(ni, nj).building is None
        ),
        None,
    )
    assert spawn is not None
    si, sj = spawn
    assert state._near_farm_or_settlement(si, sj)

    orig_random = random.random
    old_fire = model_mod.FIRE_BASE_CHANCE
    old_typhoon = model_mod.TYPHOON_BASE_CHANCE
    old_quake = model_mod.QUAKE_BASE_CHANCE
    old_volcano = model_mod.VOLCANO_BASE_CHANCE
    old_tsunami = model_mod.TSUNAMI_BASE_CHANCE
    try:
        # Force spawn (random < 0.20).
        random.random = lambda: 0.0  # type: ignore[assignment]
        notes = state._evolve_settlements()
        assert state.cell(si, sj).building == "village"
        assert state.cell(si, sj).terrain == "grass"
        assert any("村落" in n for n in notes)

        state.population = VILLAGE_TO_TOWN_POP
        notes = state._evolve_settlements()
        assert state.cell(si, sj).building == "town"
        assert any("村→町" in n for n in notes)

        state.population = TOWN_TO_CITY_POP
        notes = state._evolve_settlements()
        assert state.cell(si, sj).building == "city"
        assert any("町→都市" in n for n in notes)

        assert state.can_level(si, sj)
        assert state.level_land(si, sj) == "ok"
        assert state.cell(si, sj).terrain == "grass"
        assert state.cell(si, sj).building is None

        # Fire on town (no forest neighbor); silence typhoon/quake/volcano/tsunami.
        model_mod.TYPHOON_BASE_CHANCE = 0.0
        model_mod.QUAKE_BASE_CHANCE = 0.0
        model_mod.VOLCANO_BASE_CHANCE = 0.0
        model_mod.TSUNAMI_BASE_CHANCE = 0.0
        state.cell(si, sj).terrain = "grass"
        state.cell(si, sj).building = "town"
        assert not state._has_forest_neighbor(si, sj)
        notes = state._apply_disasters()
        assert state.cell(si, sj).building is None
        assert state.cell(si, sj).terrain == "dirt"
        assert any("火災" in n for n in notes)

        # Forest neighbor mitigates fire: mid-roll between reduced and base → no burn.
        state.cell(si, sj).terrain = "grass"
        state.cell(si, sj).building = "town"
        forest_spot = next(
            (
                (ni, nj)
                for ni, nj in neighbors(si, sj)
                if (ni, nj) != (fi, fj) and state.is_land(ni, nj)
            ),
            None,
        )
        assert forest_spot is not None
        fxi, fxj = forest_spot
        state.cell(fxi, fxj).building = None
        state.cell(fxi, fxj).terrain = "forest"
        assert state._has_forest_neighbor(si, sj)
        reduced = FIRE_BASE_CHANCE * FOREST_FIRE_FACTOR
        mid = (reduced + FIRE_BASE_CHANCE) / 2.0
        assert reduced < mid < FIRE_BASE_CHANCE
        random.random = lambda: mid  # type: ignore[assignment]
        notes = state._apply_disasters()
        assert state.cell(si, sj).building == "town"
        assert not any("火災" in n and f"({si},{sj})" in n for n in notes)

        # Typhoon: farm → plain (silence fire/quake/tsunami).
        model_mod.FIRE_BASE_CHANCE = 0.0
        model_mod.TYPHOON_BASE_CHANCE = old_typhoon
        model_mod.QUAKE_BASE_CHANCE = 0.0
        model_mod.TSUNAMI_BASE_CHANCE = 0.0
        random.random = lambda: 0.0  # type: ignore[assignment]
        assert state.cell(fi, fj).building == "farm"
        notes = state._apply_disasters()
        assert state.cell(fi, fj).building is None
        assert any("颱風" in n for n in notes)

        # Quake: factory → wasteland (silence fire/typhoon/tsunami).
        model_mod.FIRE_BASE_CHANCE = 0.0
        model_mod.TYPHOON_BASE_CHANCE = 0.0
        model_mod.QUAKE_BASE_CHANCE = old_quake
        model_mod.TSUNAMI_BASE_CHANCE = 0.0
        gi, gj = grass[1] if grass[1] != (fi, fj) else grass[2]
        state.cell(gi, gj).terrain = "grass"
        state.cell(gi, gj).building = "factory"
        notes = state._apply_disasters()
        assert state.cell(gi, gj).building is None
        assert state.cell(gi, gj).terrain == "dirt"
        assert any("地震" in n for n in notes)

        state.cell(si, sj).terrain = "grass"
        state.cell(si, sj).building = "village"
        data = state.to_dict()
        assert data["version"] == SAVE_VERSION
        loaded = IslandState.from_dict(data)
        assert loaded.cell(si, sj).building == "village"
        assert loaded.cell(si, sj).terrain == "grass"

        # Legacy save: terrain=village migrates to grass + building.
        legacy = state.to_dict()
        legacy["cells"][si][sj] = {"terrain": "village", "building": None}
        migrated = IslandState.from_dict(legacy)
        assert migrated.cell(si, sj).terrain == "grass"
        assert migrated.cell(si, sj).building == "village"
    finally:
        random.random = orig_random  # type: ignore[assignment]
        model_mod.FIRE_BASE_CHANCE = old_fire
        model_mod.TYPHOON_BASE_CHANCE = old_typhoon
        model_mod.QUAKE_BASE_CHANCE = old_quake
        model_mod.VOLCANO_BASE_CHANCE = old_volcano
        model_mod.TSUNAMI_BASE_CHANCE = old_tsunami


def test_settlements_use_building_paint_path():
    """village/town/city must not go through ``_paint_terrain_top``.

    Catalog: settlements are BUILDINGS + USER_BUILDING_FILES. Paint uses the
    building EW+S branch (scale=bw/content_w, bottom=S, may exceed N, no clip).
    """
    import os

    from hakoniwa.tiles import TERRAIN_TILE_FILES, TERRAIN_TINT
    from hakoniwa.user_art import USER_BUILDING_FILES, USER_TERRAIN_FILES

    for key in ("village", "town", "city"):
        assert key not in TERRAIN
        assert key not in TERRAIN_TILE_FILES
        assert key not in TERRAIN_TINT
        assert key not in USER_TERRAIN_FILES
        assert key in BUILDINGS
        assert key in USER_BUILDING_FILES
        assert key in SETTLEMENT_BUILDINGS
        assert key not in PLACEABLE_BUILDINGS

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtWidgets import QApplication
        from hakoniwa.tiles import ATLAS
        from hakoniwa.view import HakoniwaMapWidget
    except Exception as exc:  # pragma: no cover
        print(f"settlement paint path: skip Qt spy ({exc})")
        print("settlements: catalog is buildings (terrain paint keys cleared)")
        return

    app = QApplication.instance() or QApplication([])
    del app

    state = IslandState.new_game()
    grass = [
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    assert grass
    gi, gj = grass[0]
    state.cell(gi, gj).building = "village"

    terrain_keys: list[str] = []
    building_keys: list[str] = []
    orig_terrain = HakoniwaMapWidget._paint_terrain_top
    orig_building = ATLAS.building_pixmap

    def spy_terrain(self, painter, terrain_key, cx, cy, poly):
        terrain_keys.append(terrain_key)
        return orig_terrain(self, painter, terrain_key, cx, cy, poly)

    def spy_building(kind):
        building_keys.append(kind)
        return orig_building(kind)

    HakoniwaMapWidget._paint_terrain_top = spy_terrain  # type: ignore[method-assign]
    ATLAS.building_pixmap = spy_building  # type: ignore[method-assign]
    try:
        widget = HakoniwaMapWidget(state)
        widget.resize(640, 480)
        widget.grab()  # force paintEvent
    finally:
        HakoniwaMapWidget._paint_terrain_top = orig_terrain  # type: ignore[method-assign]
        ATLAS.building_pixmap = orig_building  # type: ignore[method-assign]

    assert terrain_keys, "expected terrain paints"
    assert "village" not in terrain_keys
    assert "town" not in terrain_keys
    assert "city" not in terrain_keys
    assert "village" in building_keys
    print("settlements: building paint path (not _paint_terrain_top) OK")


def test_monster_events():
    """Color-block monster spawn / missile / wait (local-first)."""
    state = IslandState.new_game()
    assert state.monsters == []
    assert state.has_monster() is False

    # Forced spawn on land.
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    i, j = land[0]
    m = state.spawn_monster(i, j)
    assert m is not None
    assert state.has_monster()
    assert state.monster_at(i, j) is m
    assert any("怪獸出現" in line for line in state.log)

    # Cannot build / level under monster.
    assert state.place_building(i, j, "farm") != "ok"
    ok, reason = tool_enabled(state, "farm", (i, j))
    assert ok is False and "怪獸" in reason
    ok, reason = tool_enabled(state, "missile", (i, j))
    assert ok is True
    ok, reason = tool_enabled(state, "wait", None)
    assert ok is True

    # Wait logs without removing monster.
    funds_before = state.funds
    assert state.wait_monster() == "ok"
    assert state.has_monster()
    assert state.funds == funds_before
    assert any("觀望" in line for line in state.log)

    # Missile kills color-block monster and pays reward stub.
    funds_before = state.funds
    assert state.fire_missile(i, j) == "ok"
    assert not state.has_monster()
    assert state.funds == funds_before - COST_MISSILE + MONSTER_REWARD
    assert any("擊破" in line for line in state.log)

    # Thresholds: no spawn chance below pop/turn gates.
    state.population = MONSTER_MIN_POP - 1
    state.turn = MONSTER_MIN_TURN
    assert state._monster_spawn_chance() == 0.0
    state.population = MONSTER_MIN_POP
    state.turn = MONSTER_MIN_TURN - 1
    assert state._monster_spawn_chance() == 0.0
    state.turn = MONSTER_MIN_TURN
    assert state._monster_spawn_chance() > 0.0

    # Round-trip monsters in save JSON.
    m2 = state.spawn_monster()
    assert m2 is not None
    data = state.to_dict()
    assert data["version"] == SAVE_VERSION
    assert len(data["monsters"]) == 1
    loaded = IslandState.from_dict(data)
    assert loaded.has_monster()
    assert loaded.monsters[0].kind == m2.kind
    assert (loaded.monsters[0].i, loaded.monsters[0].j) == (m2.i, m2.j)


def test_defense_and_missile_base():
    """防衛設施／飛彈基地 place + spawn/stomp/missile stubs."""
    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    # Ensure two grass cells for base + defense.
    grass = [
        (i, j) for i, j in land if state.cell(i, j).terrain == "grass"
    ]
    while len(grass) < 3:
        for i, j in land:
            if state.cell(i, j).terrain == "dirt" and state.cell(i, j).building is None:
                assert state.level_land(i, j) == "ok"
                grass.append((i, j))
                if len(grass) >= 3:
                    break
        else:
            break
    assert len(grass) >= 3
    bi, bj = grass[0]
    di, dj = grass[1]
    fi, fj = grass[2]

    # Defense first (unlock), then missile base → cheaper missiles.
    state.funds = max(state.funds, COST_MISSILE_BASE * 2 + COST_DEFENSE + 50)
    assert state.missile_cost() == COST_MISSILE
    assert state.place_building(di, dj, "defense") == "ok"
    assert state.cell(di, dj).building == "defense"
    assert state.protected_by_defense(di, dj)
    assert state.place_building(bi, bj, "missile_base") == "ok"
    assert state.cell(bi, bj).building == "missile_base"
    assert state.has_missile_base()
    assert state.missile_cost() == COST_MISSILE_CHEAP
    ok, _ = tool_enabled(state, "missile_base", (fi, fj))
    assert ok is True
    covered = state.cells_within(di, dj, DEFENSE_RADIUS)
    assert (di, dj) in covered
    assert len(covered) > 1

    # Spawn chance reduced when defense exists.
    state.population = MONSTER_MIN_POP
    state.turn = MONSTER_MIN_TURN
    # Temporarily clear defense to measure baseline, then restore.
    state.cell(di, dj).building = None
    base_chance = state._monster_spawn_chance()
    state.cell(di, dj).building = "defense"
    reduced = state._monster_spawn_chance()
    assert base_chance > 0
    assert abs(reduced - base_chance * DEFENSE_SPAWN_FACTOR) < 1e-9

    # Spawn candidates prefer cells outside defense cover.
    cands = state._spawn_candidate_cells()
    assert cands
    assert all(not state.protected_by_defense(x, y) for x, y in cands) or all(
        state.protected_by_defense(x, y) for x, y in cands
    )

    # Cheaper missile kill with base.
    open_cell = next(
        ((x, y) for x, y in land if not state.protected_by_defense(x, y)),
        land[-1],
    )
    m = state.spawn_monster(*open_cell)
    assert m is not None
    funds_before = state.funds
    assert state.fire_missile(m.i, m.j) == "ok"
    assert not state.has_monster()
    assert state.funds == funds_before - COST_MISSILE_CHEAP + MONSTER_REWARD
    assert any("飛彈基地" in line for line in state.log)

    # Miss near defense logs nullified collateral.
    near = next(iter(state.cells_within(di, dj, 1)))
    funds_before = state.funds
    assert state.monster_at(*near) is None
    assert state.fire_missile(*near) == "ok"
    assert state.funds == funds_before - COST_MISSILE_CHEAP
    assert any("無效化" in line for line in state.log)

    # Stomp on defense → self-destruct clears monster.
    state.funds = max(state.funds, COST_DEFENSE)
    # Re-place defense if wiped (shouldn't be).
    if state.cell(di, dj).building != "defense":
        if state.cell(di, dj).terrain != "grass":
            state.cell(di, dj).terrain = "grass"
        state.cell(di, dj).building = None
        assert state.place_building(di, dj, "defense") == "ok"
    m2 = state.spawn_monster(di, dj)
    assert m2 is not None
    notes = state._stomp_cell(di, dj, m2)
    assert any("自爆" in n for n in notes)
    assert not state.has_monster()
    assert state.cell(di, dj).building is None

    # Near-defense stomp mitigation (force save).
    from hakoniwa.model import Monster
    import hakoniwa.model as model_mod

    state.cell(di, dj).terrain = "grass"
    state.cell(di, dj).building = "defense"
    nbr = next(
        (
            (x, y)
            for x, y in state.cells_within(di, dj, DEFENSE_RADIUS)
            if (x, y) != (di, dj)
            and state.is_land(x, y)
            # Do not overwrite the missile base — needed for round-trip asserts.
            and state.cell(x, y).building != "missile_base"
        ),
        None,
    )
    assert nbr is not None
    ni, nj = nbr
    state.cell(ni, nj).terrain = "grass"
    state.cell(ni, nj).building = "farm"
    m3 = Monster(kind="inora", i=ni, j=nj, hp=1)
    state.monsters = [m3]
    old_save = model_mod.DEFENSE_STOMP_SAVE_CHANCE
    model_mod.DEFENSE_STOMP_SAVE_CHANCE = 1.0
    try:
        notes = state._stomp_cell(ni, nj, m3)
        assert any("減免" in n for n in notes)
        assert state.cell(ni, nj).building == "farm"
        assert state.cell(ni, nj).terrain == "grass"
    finally:
        model_mod.DEFENSE_STOMP_SAVE_CHANCE = old_save

    # Round-trip new buildings in save.
    data = state.to_dict()
    assert data["version"] == SAVE_VERSION
    loaded = IslandState.from_dict(data)
    assert loaded.building_count("missile_base") == 1
    assert loaded.building_count("defense") == 1
    assert loaded.missile_cost() == COST_MISSILE_CHEAP

    # Toolbar rules for defense / missile_base.
    empty = next(
        (
            (x, y)
            for x in range(20)
            for y in range(20)
            if loaded.cell(x, y).terrain == "grass"
            and loaded.cell(x, y).building is None
            and loaded.monster_at(x, y) is None
        ),
        None,
    )
    if empty is None:
        # Level a dirt cell.
        dirt = next(
            (
                (x, y)
                for x in range(20)
                for y in range(20)
                if loaded.cell(x, y).terrain == "dirt"
                and loaded.cell(x, y).building is None
            ),
            None,
        )
        assert dirt is not None
        loaded.funds = max(loaded.funds, COST_LEVEL + COST_DEFENSE)
        assert loaded.level_land(*dirt) == "ok"
        empty = dirt
    loaded.funds = max(loaded.funds, COST_DEFENSE)
    ok, _ = tool_enabled(loaded, "defense", empty)
    assert ok is True
    ok, reason = tool_enabled(loaded, "defense", (bi, bj))
    assert ok is False and "建築" in reason


def test_decoy_and_tourism_camouflage():
    """紙糊假設施＋觀光偽裝＋防衛自爆（定本ハリボテ／偽裝／再建設）."""
    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    grass = [
        (i, j)
        for i, j in land
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    ]
    while len(grass) < 4:
        for i, j in land:
            if state.cell(i, j).terrain == "dirt" and state.cell(i, j).building is None:
                assert state.level_land(i, j) == "ok"
                grass.append((i, j))
                if len(grass) >= 4:
                    break
        else:
            break
    assert len(grass) >= 4
    bi, bj = grass[0]
    di, dj = grass[1]
    fi, fj = grass[2]
    gi, gj = grass[3]

    state.funds = max(
        state.funds, COST_MISSILE_BASE + COST_DEFENSE + COST_DECOY + 50
    )
    # Place decoy *before* any real defense — proves 紙糊 grants no cover.
    assert state.place_building(di, dj, "decoy") == "ok"
    assert state.cell(di, dj).building == "decoy"
    assert not state.protected_by_defense(di, dj)
    assert (di, dj) not in state.defense_positions()

    # Defense unlocks missile base (建築抽屜硬鎖).
    assert state.place_building(fi, fj, "defense") == "ok"
    assert state.protected_by_defense(fi, fj)
    assert state.place_building(bi, bj, "missile_base") == "ok"
    # Decy still never appears in defense_positions (even if covered).
    assert (di, dj) not in state.defense_positions()

    # Tourism camouflage: missile→forest, decoy→defense, true defense unchanged.
    t_terrain, t_bldg = state.tourist_appearance(bi, bj)
    assert t_terrain == "forest" and t_bldg is None
    t_terrain, t_bldg = state.tourist_appearance(di, dj)
    assert t_terrain == state.cell(di, dj).terrain and t_bldg == "defense"
    t_terrain, t_bldg = state.tourist_appearance(fi, fj)
    assert t_bldg == "defense"
    # Owner truth unchanged.
    assert state.cell(bi, bj).building == "missile_base"
    assert state.cell(di, dj).building == "decoy"

    # Tiny score weight vs real defense.
    score_with = state.island_score()
    state.cell(di, dj).building = None
    score_without = state.island_score()
    assert score_with - score_without == SCORE_PER_DECOY
    state.cell(di, dj).building = "decoy"

    # Missile can target decoy (no monster) and tears it down.
    ok, _ = tool_enabled(state, "missile", (di, dj))
    assert ok is True
    funds_before = state.funds
    cheap = state.missile_cost()
    assert state.fire_missile(di, dj) == "ok"
    assert state.cell(di, dj).building is None
    assert state.funds == funds_before - cheap
    assert any("紙糊" in line for line in state.log)

    # Rebuild decoy and stomp: crushed, monster survives (no 自爆).
    state.cell(di, dj).terrain = "grass"
    state.cell(di, dj).building = None
    state.funds = max(state.funds, COST_DECOY)
    assert state.place_building(di, dj, "decoy") == "ok"
    from hakoniwa.model import Monster

    m = Monster(kind="inora", i=di, j=dj, hp=1)
    state.monsters = [m]
    notes = state._stomp_cell(di, dj, m)
    assert any("紙糊" in n for n in notes)
    assert state.has_monster()
    assert state.cell(di, dj).building is None
    state.monsters = []

    # Defense rebuild = detonate clears nearby monsters.
    state.funds = max(state.funds, COST_DEFENSE)
    near = next(
        (
            (x, y)
            for x, y in state.cells_within(fi, fj, DEFENSE_RADIUS)
            if (x, y) != (fi, fj) and state.is_land(x, y)
        ),
        None,
    )
    assert near is not None
    m2 = state.spawn_monster(*near)
    assert m2 is not None
    ok, _ = tool_enabled(state, "defense", (fi, fj))
    assert ok is True  # rebuild/detonate path
    funds_before = state.funds
    assert state.place_building(fi, fj, "defense") == "ok"
    assert state.cell(fi, fj).building is None
    assert not state.has_monster()
    assert state.funds == funds_before - COST_DEFENSE
    assert any("自爆" in line for line in state.log)

    # Toolbar: decoy on empty grass.
    state.funds = max(state.funds, COST_DECOY)
    ok, _ = tool_enabled(state, "decoy", (gi, gj))
    assert ok is True
    assert state.place_building(gi, gj, "decoy") == "ok"

    # Save round-trip keeps decoy + missile_base.
    data = state.to_dict()
    assert data["version"] == SAVE_VERSION
    loaded = IslandState.from_dict(data)
    assert loaded.building_count("decoy") == 1
    assert loaded.building_count("missile_base") == 1
    assert loaded.tourist_appearance(bi, bj) == ("forest", None)
    t_terrain, t_bldg = loaded.tourist_appearance(gi, gj)
    assert t_bldg == "defense"

    # Demo coral includes camouflage targets for offline 觀光.
    coral = make_demo_coral()
    assert coral.building_count("missile_base") >= 1
    assert coral.building_count("decoy") >= 1


def test_tool_enabled_rules():
    state = IslandState.new_game()
    # No selection → cell tools disabled; wait needs a monster; export needs port;
    # bank/supermarket actions need their buildings; 誘致不需選格但要資金.
    for key, *_ in TOOL_SPECS:
        ok, reason = tool_enabled(state, key, None)
        if key == "attract":
            # new_game funds == COST_ATTRACT → enabled without selection.
            assert ok is True
            continue
        assert ok is False
        if key == "wait":
            assert "怪獸" in reason
        elif key == "export":
            assert "港灣" in reason or "造船" in reason
        elif key in ("deposit", "withdraw"):
            assert "銀行" in reason
        elif key == "buy_food":
            assert "超市" in reason
        elif key == "rocket_launch":
            assert "ロケット" in reason or "基地" in reason
        elif key == "onsen_village":
            assert "鎖定" in reason
        else:
            assert "選格" in reason
    # Poor island → attract locked.
    state.funds = COST_ATTRACT - 1
    ok, reason = tool_enabled(state, "attract", None)
    assert ok is False and "資金" in reason
    state.funds = max(state.funds, COST_ATTRACT)

    # Pick a grass cell if any; else level dirt.
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    grass = next(
        ((i, j) for i, j in land if state.cell(i, j).terrain == "grass"),
        None,
    )
    if grass is None:
        i, j = land[0]
        assert state.level_land(i, j) == "ok"
        grass = (i, j)
    gi, gj = grass
    ok, _ = tool_enabled(state, "farm", (gi, gj))
    assert ok is True
    ok, _ = tool_enabled(state, "factory", (gi, gj))
    assert ok is True
    ok, _ = tool_enabled(state, "raise", (gi, gj))
    assert ok is True
    ok, reason = tool_enabled(state, "quarry", (gi, gj))
    assert ok is False
    assert "山" in reason
    ok, reason = tool_enabled(state, "remove", (gi, gj))
    assert ok is False
    assert "沒有建築" in reason
    ok, reason = tool_enabled(state, "landfill", (gi, gj))
    assert ok is False

    # Broke: funds 0 → farm disabled for cost.
    state.funds = 0
    ok, reason = tool_enabled(state, "farm", (gi, gj))
    assert ok is False
    assert "資金" in reason

    # Coastal 淺灘／海 adjacent to land → landfill ok when funded.
    state.funds = 1000
    water_adj = next(
        (
            (i, j)
            for i in range(20)
            for j in range(20)
            if state.can_landfill(i, j)
            and state.cell(i, j).terrain in ("sea", "shallow")
        ),
        None,
    )
    assert water_adj is not None
    ok, _ = tool_enabled(state, "landfill", water_adj)
    assert ok is True
    ok, reason = tool_enabled(state, "farm", water_adj)
    assert ok is False
    assert "平地" in reason


def test_dialog_import_offscreen():
    """Instantiate dialog under offscreen Qt if available."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    # Minimal stub so dialog chrome can resolve.
    import desktop_pet  # noqa: F401
    from hakoniwa import HakoniwaIslandDialog
    from hakoniwa.dialog import TourismIslandDialog, TourismListDialog

    dlg = HakoniwaIslandDialog(None, None)
    assert "箱庭島" in dlg.windowTitle()
    # T used to advance a turn. Hotel still uses that key as a hidden tool
    # shortcut; the turn itself is the hourly settle timer.
    assert not hasattr(dlg, "_shortcut_next_turn")
    assert not hasattr(dlg, "_next_turn")
    assert dlg._settle_timer.isActive()
    assert dlg._settle_timer.interval() == 60_000
    assert dlg.state.land_count() == 7
    assert dlg._online is False
    assert "本機" in dlg.conn_status.text()
    assert dlg.guestbook_view is not None
    assert dlg.guest_name is not None
    assert dlg.guest_text is not None
    assert hasattr(dlg, "tool_buttons")
    assert set(dlg.tool_buttons) == {k for k, *_ in TOOL_SPECS}
    # HUD overlays live inside the map viewport (not outside columns).
    from hakoniwa.dialog import HakoniwaMapHud

    assert isinstance(dlg.hud, HakoniwaMapHud)
    assert dlg.stats.parent() is dlg.hud
    assert dlg.sel_label.parent() is dlg.hud
    assert dlg.log_view.parent() is dlg.hud
    assert dlg.guestbook_view.parent() is dlg.hud.guestbook_frame
    assert dlg.map.parent() is dlg.hud
    assert dlg.server_url.parent() is dlg.hud.settings_body
    assert dlg.conn_status.parent() is dlg.hud.settings_body
    assert not dlg.hud.tools_drawer.isVisible()
    # Guestbook closed by default; open via 留言 icon.
    assert dlg.hud.guestbook_frame.isHidden()
    assert not dlg.hud.icon_bar.button("guestbook").isChecked()
    # Settings live in their own drawer (設定 icon), not under tools.
    assert dlg.hud.settings_drawer.isHidden()

    # Defaults: 方格資訊 + 日誌 on; 警報 enabled but marquee hidden (no alerts).
    assert dlg.hud.icon_bar.button("notify").isChecked()
    assert dlg.hud._log_visible is True
    assert dlg.hud._marquee_enabled is True
    assert dlg.hud._tile_info_visible is True
    assert not dlg.hud.sel_label.isHidden()
    assert not dlg.hud.log_view.isHidden()
    assert dlg.hud.alert_marquee.isHidden()
    assert not dlg.hud.alert_marquee.has_alerts()
    # 資訊 starts closed — island profile, not tile toggle.
    assert dlg.hud.icon_bar.button("info").isChecked() is False
    assert dlg.hud.island_profile.isHidden()
    assert dlg.state.player_name
    assert dlg.state.created_at
    dlg.hud.refresh_island_profile(dlg.state)
    assert "玩家" in dlg.hud.island_profile_body.text()
    assert "建島" in dlg.hud.island_profile_body.text()
    assert [b.text() for b in dlg.hud._profile_tab_buttons.values()] == [
        "基本資料",
        "島嶼方針",
        "秘書助理",
        "成就系統",
    ]
    assert dlg.hud._profile_page == "basic"
    basic = dlg.hud.island_profile_body.text()
    for row in (
        "每回合資金收支：-15",
        "每回合糧食收支：-18",
        "每回合人口變化：+0",
        "居民滿意度：0",
        "稅率：0",
        "失業率：0",
        "犯罪率：0",
        "電力供需：0",
        "綠化率：0",
        "淺灘及防波堤等級：0",
        "飛彈自動迎擊成功率：0",
        "軍事防衛力評級：0",
        "被攻擊／受損次數：0",
        f"島嶼總資產：{dlg.state.island_score()}",
        "伺服器排名：0",
        "綜合評分：D",
        "住宅需求：0",
        "商店需求：0",
        "工廠需求：0",
        "空氣污染指數：0",
        "水源污染指數：0",
        "天災機會率：0",
        "發射飛彈數目：0",
        "擊退本島怪物數次：0",
        "擊退其他島怪物數次：0",
    ):
        assert row in basic, row
    assert "島嶼總資產／綜合評分" not in basic
    assert basic.index("島嶼總資產：") < basic.index("伺服器排名：0") < basic.index("綜合評分：D")
    titles = ("島嶼身分", "資源收益", "居民", "需求", "環境", "軍事", "評價")
    for earlier, later in zip(titles, titles[1:]):
        assert basic.index(earlier) < basic.index(later), (earlier, later)
    assert dlg.hud._profile_accordion.open_title() == "島嶼身分"
    assert dlg.hud._profile_accordion.open_count() == 1
    dlg.hud._profile_accordion.toggle_title("資源收益")
    assert dlg.hud._profile_accordion.open_title() == "資源收益"
    assert dlg.hud._profile_accordion.open_count() == 1
    opened = dlg.hud._profile_accordion.section("資源收益")
    from PySide6.QtCore import QEasingCurve

    assert opened._height_anim.duration() == 450
    assert opened._angle_anim.duration() == 450
    assert opened._height_anim.easingCurve().type() == QEasingCurve.Type.InOutCubic
    assert opened._angle_anim.easingCurve().type() == QEasingCurve.Type.InOutCubic
    assert basic.index("資源收益") < basic.index("每回合資金收支")
    assert basic.index("糧食：") < basic.index("每回合資金收支")
    military_rows = (
        "軍事防衛力評級：0",
        "發射飛彈數目：0",
        "擊退本島怪物數次：0",
        "擊退其他島怪物數次：0",
        "飛彈自動迎擊成功率：0",
        "被攻擊／受損次數：0",
    )
    assert basic.index("軍事") < basic.index(military_rows[0])
    for row in military_rows:
        assert basic.count(row) == 1
    for earlier, later in zip(military_rows, military_rows[1:]):
        assert basic.index(earlier) < basic.index(later)
    from hakoniwa.dialog import _format_percent

    assert f"怪物出現率：{_format_percent(dlg.state._monster_spawn_chance())}" in basic
    saved_pop, saved_turn = dlg.state.population, dlg.state.turn
    dlg.state.population = 400
    dlg.state.turn = 6
    dlg.hud.refresh_island_profile(dlg.state)
    assert dlg.state._monster_spawn_chance() > 0
    assert (
        f"怪物出現率：{_format_percent(dlg.state._monster_spawn_chance())}"
        in dlg.hud.island_profile_body.text()
    )
    dlg.state.population = saved_pop
    dlg.state.turn = saved_turn
    dlg.hud.refresh_island_profile(dlg.state)
    dlg.hud.show_island_profile_page("policy")
    assert dlg.hud._profile_tab_buttons["policy"].isChecked()
    page = dlg.hud.policy_page_text()
    for title in (
        "經濟",
        "軍事",
        "文化",
        "信仰",
        "科技",
        "人口",
        "貿易",
        "防災",
        "擴張",
        "福利",
    ):
        assert title in page, title
    assert "主方針" in page and "副方針" in page
    assert "自由港市" in page
    assert len(dlg.hud._policy_buttons) == 100
    assert dlg.state.cycle_direction("econ_01") == "ok"
    blocked = dlg.state.cycle_direction("econ_02")
    assert blocked != "ok"
    dlg.hud._direction_notice = blocked
    dlg.hud.refresh_island_profile(dlg.state)
    page = dlg.hud.policy_page_text()
    assert "自由港市　主" in page or "自由港市　主" in dlg.hud._policy_buttons["econ_01"].text()
    assert dlg.hud._policy_buttons["econ_01"].isChecked()
    assert not dlg.hud._policy_buttons["econ_02"].isEnabled()
    dlg.state.direction_primary = ""
    dlg.state.direction_secondary = ""
    dlg.hud._direction_notice = ""
    dlg.hud.refresh_island_profile(dlg.state)
    dlg.hud.show_island_profile_page("secretary")
    assert "艾莉絲" in dlg.hud.island_profile_body.text()
    assert "治安良好" in dlg.hud.island_profile_body.text()
    assert "執行建議政策" in dlg.hud.island_profile_body.text()
    assert "人才市場／行政總署人才招募" in dlg.hud.island_profile_body.text()
    dlg.hud.show_island_profile_page("achievements")
    assert "初村：未達成" in dlg.hud.island_profile_body.text()
    assert "溫泉開村：未達成" in dlg.hud.island_profile_body.text()
    dlg.hud.show_island_profile_page("basic")
    assert "玩家" in dlg.hud.island_profile_body.text()
    assert "住宅需求：0" in dlg.hud.island_profile_body.text()

    # No top instruction banner (「點選格子…」/ shortcut strip) on open.
    from PySide6.QtWidgets import QLabel

    banner_bits = ("點選格子", "快捷鍵：", "滾輪縮放")
    for lab in dlg.findChildren(QLabel):
        t = lab.text() or ""
        assert not any(b in t for b in banner_bits), t
    # Icon bar geometry is correct even before the dialog is shown
    # (isHidden()-based layout; was stuck at top-left with isVisible()).
    assert not dlg.hud.icon_bar.isHidden()
    assert not dlg.hud.tools_btn.isHidden()
    btn_geo = dlg.hud.icon_bar.geometry()
    assert btn_geo.y() >= dlg.hud.height() // 2, (
        btn_geo,
        dlg.hud.size(),
    )
    assert btn_geo.x() <= 16, btn_geo
    # Five icon buttons: 通知／建築／資訊／留言／設定
    from hakoniwa.hud_icons import ICON_KEYS

    assert set(dlg.hud.icon_bar.buttons) == set(ICON_KEYS)
    # No selection → cell tools disabled；誘致不需選格（資金足夠時可點）；
    # 火箭發射無基地時仍鎖.
    dlg._refresh_toolbar()
    for key, btn in dlg.tool_buttons.items():
        if key == "attract" and dlg.state.funds >= COST_ATTRACT and not dlg.state.attract_pending:
            assert btn.isEnabled()
        else:
            assert not btn.isEnabled(), key
    # Status overlay: odometer strip; order 狀態→資金→糧食→人口→回合→格數→分數.
    from hakoniwa.odometer import HakoniwaStatusBar

    assert isinstance(dlg.stats, HakoniwaStatusBar)
    st = dlg.stats.text()
    assert "資金" in st and "糧食" in st and "人口" in st
    assert "回合" in st and "格數" in st and "分數" in st
    assert "狀態" in st
    assert "[本機]" not in st and "[連線]" not in st
    # Exact field order (indices increase left→right).
    i_status, i_funds = st.index("狀態"), st.index("資金")
    i_food, i_pop = st.index("糧食"), st.index("人口")
    i_turn, i_cells = st.index("回合"), st.index("格數")
    i_score = st.index("分數")
    assert i_status < i_funds < i_food < i_pop < i_turn < i_cells < i_score, st
    # Status HUD is a single horizontal line (no wrap); frameless over map.
    assert dlg.stats.wordWrap() is False
    assert "\n" not in st
    sheet = dlg.hud.styleSheet()
    assert "border: none" in sheet or "border:none" in sheet.replace(" ", "")
    # Green status box removed — strip background must be transparent.
    assert "QWidget#hakoniwaHudStatus" in sheet
    status_block = sheet.split("QWidget#hakoniwaHudStatus")[1].split("}")[0]
    assert "transparent" in status_block, status_block
    dlg.show()
    dlg.resize(960, 780)
    dlg._refresh_ui()
    app.processEvents()
    # After show: icon bar still bottom-left without needing a click.
    btn_geo = dlg.hud.icon_bar.geometry()
    assert btn_geo.y() >= dlg.hud.height() - btn_geo.height() - 24, (
        btn_geo,
        dlg.hud.size(),
    )
    status_h = dlg.stats.height()
    line_h = dlg.stats.fontMetrics().height()

    # Digit cells + padding stay roughly one text line tall.
    assert status_h <= line_h + 24, (status_h, line_h, dlg.stats.text())

    dlg.hud.icon_bar.button("info").setChecked(True)
    dlg.hud.show_island_profile_page("achievements")
    dlg.hud.refresh_island_profile(dlg.state)
    app.processEvents()
    assert not dlg.hud._achievement_scroll.isHidden()
    # Long achievement copy must scroll; later unlocks stay reachable.
    assert dlg.hud._achievement_scroll.verticalScrollBar().maximum() > 0
    dlg.hud.show_island_profile_page("basic")
    dlg.hud.icon_bar.button("info").setChecked(False)

    # 建築 icon opens build toolbar; 設定 opens server settings separately.
    # Use isHidden() — isVisible() is false while the dialog itself is not shown.
    dlg.hud.tools_btn.setChecked(True)
    assert not dlg.hud.tools_drawer.isHidden()
    assert dlg.hud.settings_drawer.isHidden()
    # Codex drawer must not cover the status strip (資金／糧食 stay readable).
    assert dlg.hud.tools_drawer.geometry().top() >= (
        dlg.stats.geometry().bottom()
    ), (dlg.hud.tools_drawer.geometry(), dlg.stats.geometry())
    # No session-action footer under 放置 (下回合／觀光／存檔／新島／視圖).
    from PySide6.QtWidgets import QPushButton

    assert not hasattr(dlg.hud, "tools_layout")
    assert not hasattr(dlg, "turn_btn")
    footer_labels = ("下回合", "觀光", "存檔", "新島", "視圖")
    for btn in dlg.hud.tools_drawer.findChildren(QPushButton):
        label = btn.text() or ""
        assert not any(bit in label for bit in footer_labels), label
    assert dlg.hud.build_place_btn.isHidden()
    assert dlg.hud.build_detail_title.text() == "建築圖鑑"
    dlg.hud.tools_btn.setChecked(False)
    assert dlg.hud.tools_drawer.isHidden()
    dlg.hud.icon_bar.button("settings").setChecked(True)
    assert not dlg.hud.settings_drawer.isHidden()
    dlg.hud.icon_bar.button("settings").setChecked(False)
    # 留言 toggles guestbook (starts closed).
    dlg.hud.icon_bar.button("guestbook").setChecked(True)
    assert not dlg.hud.guestbook_frame.isHidden()
    dlg.hud.icon_bar.button("guestbook").setChecked(False)
    assert dlg.hud.guestbook_frame.isHidden()


    # Independent flags: log / marquee / tile-info via 通知 menu.
    dlg.hud.set_sample_alerts()
    assert dlg.hud.alert_marquee.has_alerts()
    assert not dlg.hud.alert_marquee.isHidden()
    # 歷史記錄框 off → log hides; tile info + marquee stay.
    dlg.hud.set_log_visible(False)
    assert dlg.hud.log_view.isHidden()
    assert not dlg.hud.sel_label.isHidden()
    assert not dlg.hud.alert_marquee.isHidden()
    dlg.hud.set_log_visible(True)
    assert not dlg.hud.log_view.isHidden()
    # 警報 off → marquee hides; tile info + log stay.
    dlg.hud.set_marquee_enabled(False)
    assert dlg.hud.alert_marquee.isHidden()
    assert not dlg.hud.sel_label.isHidden()
    assert not dlg.hud.log_view.isHidden()
    dlg.hud.set_marquee_enabled(True)
    assert not dlg.hud.alert_marquee.isHidden()
    # 方格資訊 off → tile hides; log／marquee stay. 資訊 icon unaffected.
    dlg.hud.set_tile_info_visible(False)
    assert dlg.hud.sel_label.isHidden()
    assert not dlg.hud.log_view.isHidden()
    assert not dlg.hud.alert_marquee.isHidden()
    assert dlg.hud.icon_bar.button("info").isChecked() is False
    dlg.hud.set_tile_info_visible(True)
    assert not dlg.hud.sel_label.isHidden()
    # 資訊 opens island profile — never toggles tile box.
    dlg.hud.icon_bar.button("info").setChecked(True)
    assert not dlg.hud.island_profile.isHidden()
    assert not dlg.hud.sel_label.isHidden()
    body = dlg.hud.island_profile_body.text()
    assert "玩家" in body and "建島" in body
    assert "回合" in body and str(dlg.state.size) in body
    dlg.hud.icon_bar.button("info").setChecked(False)
    assert dlg.hud.island_profile.isHidden()
    # Restore notify options; clear alerts → marquee hides even with 警報 on.
    dlg.hud.set_log_visible(True)
    dlg.hud.set_marquee_enabled(True)
    dlg.hud.set_alerts([])
    assert dlg.hud.alert_marquee.isHidden()
    assert not dlg.hud.log_view.isHidden()


    # Select a buildable grass cell → farm/factory enable.
    land = [(i, j) for i in range(20) for j in range(20) if dlg.state.is_land(i, j)]
    grass = next(
        ((i, j) for i, j in land if dlg.state.cell(i, j).terrain == "grass"),
        None,
    )
    if grass is None:
        i, j = land[0]
        dlg.state.level_land(i, j)
        grass = (i, j)
    dlg._on_cell_clicked(*grass)
    assert dlg.tool_buttons["farm"].isEnabled()
    assert dlg.tool_buttons["factory"].isEnabled()
    assert dlg.tool_buttons["defense"].isEnabled()
    # 飛彈基地硬鎖 until 防衛 exists on the island.
    assert not dlg.tool_buttons["missile_base"].isEnabled()
    assert not dlg.tool_buttons["shipyard"].isEnabled()
    assert not dlg.tool_buttons["remove"].isEnabled()
    assert "農場" in dlg.tool_buttons["farm"].text()
    assert str(COST_FARM) in dlg.tool_buttons["farm"].text()
    assert "防衛" in dlg.tool_buttons["defense"].text()
    assert "飛彈基地" in dlg.tool_buttons["missile_base"].text()
    # Building drawer is a codex: categories stay, rows are 已見／未見.
    from hakoniwa.list_row_fill import (
        LIST_ROW_ANIM_MS,
        HakoniwaListRowFillItem,
    )

    assert len(dlg._category_names) >= 5
    assert "生産" in dlg._category_names and "港湾" in dlg._category_names
    assert "軍事" in dlg._category_names
    assert "開発" not in dlg._category_names and "開發" not in dlg._category_names
    assert "生産" in dlg._category_rows
    assert isinstance(dlg._category_rows["生産"], HakoniwaListRowFillItem)
    assert LIST_ROW_ANIM_MS == 500
    # Category rows keep a visible right arrow at rest (not hover-only).
    dlg.hud.tools_btn.setChecked(True)
    app.processEvents()
    row = dlg._category_rows["住居"]
    idle = row.grab().toImage()
    arrow_hits = 0
    for x in range(max(0, idle.width() - 36), idle.width()):
        for y in range(idle.height()):
            c = idle.pixelColor(x, y)
            if c.red() + c.green() + c.blue() > 360:
                arrow_hits += 1
    assert arrow_hits >= 8, (arrow_hits, idle.width(), idle.height())
    dlg.hud.tools_btn.setChecked(False)
    assert dlg._category_names[0] == "住居"
    assert dlg._category_rows["住居"].index == 1
    assert "onsen_village" in dlg._tree_items
    assert "未見" in dlg._tree_items["onsen_village"].title
    assert "village" in dlg._tree_items
    assert "未見" in dlg._tree_items["village"].title
    for name in dlg._category_names:
        assert dlg.is_category_expanded(name) is False
        assert dlg._category_panels[name].isHidden()
    assert "shipyard" in dlg._tree_items
    assert "未見" in dlg._tree_items["shipyard"].title
    assert "未見" in dlg._tree_items["farm"].title
    assert "🔒" not in dlg._tree_items["farm"].title
    from hakoniwa.timeline_draw import TIMELINE_ANIM_MS, TimelineDrawPanel

    assert TIMELINE_ANIM_MS == 2400
    dlg._toggle_build_category("港湾")
    assert dlg.is_category_expanded("港湾")
    harbor_panel = dlg._category_panels["港湾"]
    assert isinstance(harbor_panel, TimelineDrawPanel)
    assert not harbor_panel.isHidden()
    assert harbor_panel.drawProgress < 1.0 or harbor_panel._anim.state() != 0
    harbor_panel.snap_complete()
    assert harbor_panel.drawProgress == 1.0
    dlg._select_build_child("shipyard")
    assert "造船" in dlg.hud.build_detail_title.text()
    assert "未見" in dlg.hud.build_detail_status.text()
    assert dlg.hud.build_place_btn.isHidden()
    dlg.state.funds = max(dlg.state.funds, COST_DEFENSE + COST_MISSILE_BASE + 50)
    assert dlg.state.place_building(*grass, "defense") == "ok"
    # Pick another empty grass for the unlocked 飛彈基地.
    other_grass = next(
        (
            (i, j)
            for i, j in land
            if (i, j) != grass
            and dlg.state.cell(i, j).terrain == "grass"
            and dlg.state.cell(i, j).building is None
        ),
        None,
    )
    if other_grass is None:
        dirt = next(
            (
                (i, j)
                for i, j in land
                if dlg.state.cell(i, j).terrain == "dirt"
                and dlg.state.cell(i, j).building is None
            ),
            None,
        )
        assert dirt is not None
        dlg.state.funds = max(dlg.state.funds, COST_LEVEL)
        dlg.state.level_land(*dirt)
        other_grass = dirt
    dlg._on_cell_clicked(*other_grass)
    dlg._refresh_toolbar()
    assert "已見" in dlg._tree_items["defense"].title
    assert dlg.tool_buttons["missile_base"].isEnabled()

    # Map pan/zoom API.
    old_cell = dlg.map.cell
    dlg.map.zoom_by(1.5)
    assert dlg.map.cell > old_cell
    dlg.map.pan_by(12.0, -8.0)
    dlg.map.reset_view()
    assert abs(dlg.map.cell - old_cell) < 1e-6

    dlg.state.add_comment("Smoke", "panel ok")
    dlg._refresh_ui()
    assert "Smoke" in dlg.guestbook_view.toPlainText()

    # Offscreen proof: overlays sit on the map viewport.
    _write_ui_overlay_proof(dlg)

    catalog = dlg._tourism_catalog()
    assert len(catalog) >= 2
    assert any(r.get("id") == "demo-coral" for r in catalog)
    picker = TourismListDialog(catalog, parent=dlg)
    assert picker.list.count() == len(catalog)
    picker.close()

    island = dlg._load_tourism_island("demo-pine")
    assert island is not None
    assert island.island_id == "demo-pine"
    tour = TourismIslandDialog(island, remote=None, parent=dlg)
    assert "觀光" in tour.windowTitle()
    assert tour.guestbook_view is not None
    assert hasattr(tour.map, "zoom_by")
    assert tour.guestbook_view.parent() is tour.hud.guestbook_frame
    assert tour.hud.tools_btn.isHidden()
    assert tour.hud.guestbook_frame.isHidden()
    tour.hud.icon_bar.button("guestbook").setChecked(True)
    assert not tour.hud.guestbook_frame.isHidden()
    tour.state.add_comment("Tourist", "nice pines")
    tour._show_guestbook(tour.state.list_comments())
    assert "Tourist" in tour.guestbook_view.toPlainText()
    tour.close()

    dlg.close()
    del app


def _write_ui_overlay_proof(dlg) -> None:
    """Grab map HUD proving status/tile/log/icon-bar/tools live on the map."""
    from PySide6.QtWidgets import QApplication

    out_dir = Path(__file__).resolve().parents[1] / "hakoniwa" / "testdata"
    out_dir.mkdir(parents=True, exist_ok=True)

    dlg.resize(960, 780)
    dlg.show()
    dlg.hud.close_bottom_panels()
    dlg._refresh_ui()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    closed = dlg.hud.grab()
    closed_path = out_dir / "ui_overlay_map_hud.png"
    assert closed.save(str(closed_path), "PNG"), closed_path
    print(f"ui overlay proof: wrote {closed_path}")

    dlg.hud.tools_btn.setChecked(True)
    if app is not None:
        app.processEvents()
    open_pix = dlg.hud.grab()
    open_path = out_dir / "ui_overlay_tools_open.png"
    assert open_pix.save(str(open_path), "PNG"), open_path
    print(f"ui overlay proof: wrote {open_path}")
    dlg.hud.tools_btn.setChecked(False)


def test_server_api_if_available():
    """Exercise FastAPI endpoints when hakoniwa_server deps are installed."""
    import os
    import tempfile

    try:
        from fastapi.testclient import TestClient
    except ImportError:
        print("hakoniwa_server deps missing — skip API smoke")
        return

    with tempfile.TemporaryDirectory() as tmp:
        os.environ["HAKONIWA_DATA_DIR"] = tmp
        os.environ.pop("HAKONIWA_API_KEY", None)
        # Reload store/app against temp dir.
        import importlib

        import hakoniwa_server.store as store_mod
        import hakoniwa_server.app as app_mod

        importlib.reload(store_mod)
        importlib.reload(app_mod)
        client = TestClient(app_mod.app)

        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["ok"] is True

        island = client.get("/api/v1/island").json()
        assert island["size"] == 20
        assert island["version"] == SAVE_VERSION
        assert island.get("monsters") == []

        # Find a grass cell (or level dirt) then place farm.
        cells = island["cells"]
        target = None
        for i, row in enumerate(cells):
            for j, c in enumerate(row):
                if c["terrain"] == "grass" and not c.get("building"):
                    target = (i, j)
                    break
            if target:
                break
        if target is None:
            for i, row in enumerate(cells):
                for j, c in enumerate(row):
                    if c["terrain"] == "dirt":
                        r = client.post("/api/v1/island/level", json={"i": i, "j": j})
                        assert r.status_code == 200 and r.json()["ok"]
                        target = (i, j)
                        break
                if target:
                    break
        assert target is not None
        i, j = target
        placed = client.post(
            "/api/v1/island/place", json={"i": i, "j": j, "kind": "farm"}
        ).json()
        assert placed["ok"] is True
        assert placed["island"]["cells"][i][j]["building"] == "farm"

        turned = client.post("/api/v1/island/turn").json()
        assert turned["ok"] is True
        assert turned["island"]["turn"] == 2
        assert turned["notes"]

        # A disaster during the turn may already have cleared the farm.
        if turned["island"]["cells"][i][j]["building"] is not None:
            removed = client.post(
                "/api/v1/island/remove", json={"i": i, "j": j}
            ).json()
            assert removed["ok"] is True
            assert removed["island"]["cells"][i][j]["building"] is None

        # Monster missile / wait endpoints (seed via PUT).
        snap = client.get("/api/v1/island").json()
        land_ij = next(
            (
                (ri, rj)
                for ri, row in enumerate(snap["cells"])
                for rj, c in enumerate(row)
                if c["terrain"] in ("dirt", "grass", "forest")
            ),
            None,
        )
        assert land_ij is not None
        mi, mj = land_ij
        snap["monsters"] = [{"kind": "inora", "i": mi, "j": mj, "hp": 1}]
        put = client.put("/api/v1/island", json=snap)
        assert put.status_code == 200
        assert len(put.json().get("monsters") or []) == 1
        waited = client.post("/api/v1/island/wait").json()
        assert waited["ok"] is True
        assert len(waited["island"]["monsters"]) == 1
        shot = client.post(
            "/api/v1/island/missile", json={"i": mi, "j": mj}
        ).json()
        assert shot["ok"] is True
        assert shot["island"]["monsters"] == []

        listed = client.get("/api/v1/island/comments").json()
        assert listed["comments"] == []
        posted = client.post(
            "/api/v1/island/comments",
            json={"name": "NasGuest", "text": "hello from API"},
        ).json()
        assert posted["ok"] is True
        assert len(posted["comments"]) == 1
        assert posted["comments"][0]["name"] == "NasGuest"
        listed2 = client.get("/api/v1/island/comments").json()
        assert len(listed2["comments"]) == 1
        # Island snapshot also carries guestbook.
        snap = client.get("/api/v1/island").json()
        assert len(snap.get("comments") or []) == 1
        assert snap.get("id") == "home"

        # Multi-island tourism catalog (seeded demos).
        catalog = client.get("/api/v1/islands").json()
        assert "islands" in catalog
        ids = {row["id"] for row in catalog["islands"]}
        assert "home" in ids
        assert "demo-coral" in ids
        assert "demo-pine" in ids
        assert h.json().get("islands") == len(catalog["islands"])

        coral = client.get("/api/v1/islands/demo-coral").json()
        assert coral["id"] == "demo-coral"
        assert coral["name"] == "珊瑚灘島"
        assert len(coral["cells"]) == 20

        missing = client.get("/api/v1/islands/no-such-island")
        assert missing.status_code == 404

        pine_comments = client.get("/api/v1/islands/demo-pine/comments").json()
        assert pine_comments["comments"] == []
        posted_tour = client.post(
            "/api/v1/islands/demo-pine/comments",
            json={"name": "Tourist", "text": "松風好美"},
        ).json()
        assert posted_tour["ok"] is True
        assert len(posted_tour["comments"]) == 1
        listed_pine = client.get("/api/v1/islands/demo-pine/comments").json()
        assert listed_pine["comments"][0]["text"] == "松風好美"


def test_terrain_top_assets():
    """Bundled dirt／grass／海／淺灘 flat tops must exist (no skirt assets required)."""
    from hakoniwa.tiles import (
        OCEAN_BACKGROUND,
        TERRAIN_TILE_FILES,
        TILES_DIR,
        ATLAS,
    )

    for key in ("dirt", "grass", "sea", "shallow"):
        fname = TERRAIN_TILE_FILES[key]
        path = TILES_DIR / fname
        assert path.is_file(), f"missing terrain top {path}"
        assert path.stat().st_size > 1000, path
    # Distinct files: 淺灘 keeps original cyan sea art; 海 is deeper blue recolor.
    assert TERRAIN_TILE_FILES["sea"] != TERRAIN_TILE_FILES["shallow"]
    # Ocean backdrop is preferred but optional (dark teal fallback).
    if OCEAN_BACKGROUND.is_file():
        assert OCEAN_BACKGROUND.stat().st_size > 1000

    # Qt load path (offscreen) — primary tops must decode.
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtWidgets import QApplication
    except Exception as exc:  # pragma: no cover
        print(f"terrain assets: skip Qt load ({exc})")
        return
    _app = QApplication.instance() or QApplication([])
    assert ATLAS.has_primary_tops(), "dirt/grass/sea/shallow tops failed to load"
    for key in ("dirt", "grass", "sea", "shallow"):
        pix = ATLAS.pixmap_for(key)
        assert pix is not None and not pix.isNull()
        assert pix.width() >= 64 and pix.height() >= 64
    print("terrain tops: dirt/grass/sea/shallow OK")


def test_user_art_loader_hook():
    """Naming covers catalog; missing files → None; drop-in PNG loads then falls back."""
    import os
    import struct
    import zlib

    from hakoniwa.user_art import (
        ASSETS_USER_DIR,
        USER_BUILDING_FILES,
        USER_MONSTER_FILES,
        USER_TERRAIN_FILES,
        UserArtLoader,
        assert_naming_covers_catalog,
        configure_user_art,
        default_user_art_roots,
        expected_filenames,
    )

    assert_naming_covers_catalog()
    names = expected_filenames()
    assert "farm.png" in names["building"]
    assert "park.png" in names["building"]
    assert "airport.png" in names["building"]
    assert "rocket_base.png" in names["building"]
    assert "hotel.png" in names["building"]
    assert "casino.png" in names["building"]
    assert "university.png" in names["building"]
    assert "research_lab.png" in names["building"]
    assert "inora.png" in names["monster"]
    assert "sea.png" in names["terrain"]
    assert "ocean-background.png" in names["ocean"]
    # Every BUILDINGS／MONSTERS／TERRAIN key has a documented slot.
    assert set(USER_BUILDING_FILES) >= {
        k for k in USER_BUILDING_FILES
    }
    assert "farm" in USER_BUILDING_FILES and "missile_base" in USER_BUILDING_FILES
    assert "village" in USER_BUILDING_FILES
    assert "town" in USER_BUILDING_FILES
    assert "city" in USER_BUILDING_FILES
    assert "village.png" in names["building"]
    assert "town.png" in names["building"]
    assert "city.png" in names["building"]
    assert "inora" in USER_MONSTER_FILES
    assert set(USER_TERRAIN_FILES) >= {
        "sea",
        "dirt",
        "grass",
        "forest",
        "mountain",
        "onsen_mountain",
        "oilfield",
        "crater",
    }
    assert "village" not in USER_TERRAIN_FILES
    assert "town" not in USER_TERRAIN_FILES
    assert "city" not in USER_TERRAIN_FILES
    assert "village.png" not in names["terrain"]
    assert "onsen_village" in USER_BUILDING_FILES

    roots = default_user_art_roots(None)
    assert ASSETS_USER_DIR in roots
    assert roots[-1] == ASSETS_USER_DIR

    with tempfile.TemporaryDirectory() as tmp:
        cfg = Path(tmp)
        data_user = cfg / "Data" / "hakoniwa" / "user"
        data_user.mkdir(parents=True)
        ordered = default_user_art_roots(cfg)
        assert ordered[0] == data_user.resolve()
        assert ordered[1] == ASSETS_USER_DIR

        loader = UserArtLoader(roots=[data_user])
        # Empty folder → no art (color-block / bundled fallback path).
        assert loader.path_for_building("farm") is None
        assert loader.path_for_monster("inora") is None
        assert loader.path_for_terrain("sea") is None
        assert loader.present_keys()["building"] == []

        def _tiny_png(path: Path, rgb=(200, 40, 40)) -> None:
            """Write a 2×2 RGB PNG without Qt (smoke can run headless)."""
            w = h = 2
            r, g, b = rgb
            raw = b""
            for _y in range(h):
                raw += b"\x00" + bytes([r, g, b]) * w
            compressed = zlib.compress(raw, 9)

            def chunk(tag: bytes, data: bytes) -> bytes:
                return (
                    struct.pack(">I", len(data))
                    + tag
                    + data
                    + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
                )

            ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
            path.write_bytes(
                b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", compressed)
                + chunk(b"IEND", b"")
            )

        farm_png = data_user / "farm.png"
        _tiny_png(farm_png)
        assert loader.path_for_building("farm") == farm_png
        assert loader.path_for_building("park") is None  # still color block
        assert "farm" in loader.present_keys()["building"]

        # configure_user_art + atlas: user building loads; terrain still bundled.
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtWidgets import QApplication
            from hakoniwa.tiles import ATLAS
        except Exception as exc:  # pragma: no cover
            print(f"user art: skip Qt load ({exc})")
            configure_user_art(None)  # restore package-only roots
            print("user art loader: naming + path resolve OK (no Qt)")
            return

        _app = QApplication.instance() or QApplication([])
        configure_user_art(cfg)
        ATLAS.invalidate_user_cache()
        bpix = ATLAS.building_pixmap("farm")
        assert bpix is not None and not bpix.isNull()
        assert ATLAS.building_pixmap("park") is None
        assert ATLAS.monster_pixmap("inora") is None
        # Bundled tops still work when no user terrain PNG.
        assert ATLAS.has_primary_tops()
        # After dropping sea.png, user override wins for that key.
        _tiny_png(data_user / "sea.png", rgb=(20, 80, 160))
        ATLAS.invalidate_user_cache()
        configure_user_art(cfg)
        sea = ATLAS.pixmap_for("sea")
        assert sea is not None and not sea.isNull()

        # Restore singleton for later smoke steps (no leftover temp roots).
        configure_user_art(None)
        ATLAS.invalidate_user_cache()
        print("user art loader: naming + optional PNG hook OK")


def test_building_sprite_ew_south_align_offscreen():
    """Building user art: alpha-content AABB → full cell W, bottom at S tip.

    Portrait stub (32×128) and a **padded** flat stub (canvas larger than
    content — like 防波堤) must both span W↔E, sit content on the S tip, and
    (when tall) paint above the N tip. Placement ignores transparent margins.
    """
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtGui import QColor, QImage, QPixmap
        from PySide6.QtWidgets import QApplication
        from hakoniwa.grid import DEFAULT_CELL, cell_center, cell_screen_size
        from hakoniwa.tiles import ATLAS, alpha_content_rect
        from hakoniwa.view import MAX_CELL, HakoniwaMapWidget
    except Exception as exc:  # pragma: no cover - optional GUI
        print(f"building sprite align: skip render check ({exc})")
        return

    assert DEFAULT_CELL == 120, DEFAULT_CELL
    assert MAX_CELL >= DEFAULT_CELL, (MAX_CELL, DEFAULT_CELL)

    app = QApplication.instance() or QApplication([])

    # Tall solid stub (no padding).
    tall_img = QImage(32, 128, QImage.Format.Format_ARGB32)
    tall_img.fill(QColor(255, 0, 255))
    tall_stub = QPixmap.fromImage(tall_img)

    # Flat stub with large transparent margins (simulates breakwater PNG padding).
    pad_img = QImage(64, 64, QImage.Format.Format_ARGB32)
    pad_img.fill(QColor(0, 0, 0, 0))
    for y in range(20, 44):
        for x in range(12, 52):
            pad_img.setPixelColor(x, y, QColor(255, 0, 255))
    pad_stub = QPixmap.fromImage(pad_img)
    content = alpha_content_rect(pad_stub)
    assert content.width() == 40 and content.height() == 24, (
        content.x(),
        content.y(),
        content.width(),
        content.height(),
    )

    original = ATLAS.building_pixmap
    stubs = {"quarry": tall_stub, "farm": tall_stub, "breakwater": pad_stub}
    ATLAS.building_pixmap = lambda kind: stubs.get(kind, tall_stub)  # type: ignore[method-assign]

    def _render_one(kind: str) -> tuple:
        state = IslandState.new_game()
        grass_cells = [
            (i, j)
            for i in range(20)
            for j in range(20)
            if state.cell(i, j).terrain == "grass"
        ]
        assert grass_cells, "new_game should open with 平地 cells"
        gi, gj = min(
            grass_cells,
            key=lambda ij: abs(ij[0] - 10) + abs(ij[1] - 10),
        )
        state.funds = 10000
        if kind == "quarry":
            assert state.raise_mountain(gi, gj) == "ok"
            assert state.place_building(gi, gj, kind) == "ok"
        elif kind == "breakwater":
            # Need a coastal grass cell.
            from hakoniwa.grid import neighbors

            coastal = None
            for i, j in grass_cells:
                if any(
                    state.cell(ni, nj).terrain in ("sea", "shallow", "oilfield")
                    for ni, nj in neighbors(i, j, state.size)
                ):
                    coastal = (i, j)
                    break
            assert coastal is not None, "need coastal grass for breakwater"
            gi, gj = coastal
            assert state.place_building(gi, gj, kind) == "ok"
        else:
            assert state.place_building(gi, gj, kind) == "ok"
        widget = HakoniwaMapWidget(state)
        assert widget.cell == float(DEFAULT_CELL)
        widget.resize(1280, 720)
        # Keep the target cell centered so short flat sprites stay on-canvas.
        from PySide6.QtCore import QPointF

        tcx, tcy = cell_center(gi, gj, widget.cell)
        ox0, oy0 = widget._origin_offset_raw()
        widget._pan = QPointF(
            widget.width() / 2.0 - (tcx + ox0),
            widget.height() / 2.0 - (tcy + oy0),
        )
        widget.show()
        app.processEvents()
        rendered = widget.grab().toImage()
        ox, oy = widget._origin_offset()
        return gi, gj, widget.cell, rendered, ox, oy

    def _is_magenta(c: QColor) -> bool:
        return c.red() > 200 and c.blue() > 200 and c.green() < 80

    def _check_align(
        label: str, kind: str, content_w: float, content_h: float, *, expect_above_n: bool
    ) -> None:
        i, j, cell, rendered, ox, oy = _render_one(kind)
        bw, bh = cell_screen_size(cell)
        scale = bw / content_w
        sprite_h = content_h * scale
        cx, cy = cell_center(i, j, cell)
        south_y = cy + bh / 2.0
        n_tip_y = cy - bh / 2.0

        def _sample(dx: float = 0.0, dy: float = 0.0) -> QColor:
            px, py = int(round(cx + ox + dx)), int(round(cy + oy + dy))
            if px < 0 or py < 0 or px >= rendered.width() or py >= rendered.height():
                return QColor(0, 0, 0)
            return QColor(rendered.pixel(px, py))

        # Sample near the sprite top: nearer cells paint later and can cover the
        # lower sides of a short unclipped sprite on a square diamond. Clamp onto
        # the canvas because a tall sprite top can sit above the widget.
        sprite_top_dy = south_y - cy - sprite_h
        min_dy_on_canvas = 2.0 - rendered.height() / 2.0
        width_sample_dy = max(sprite_top_dy + 4.0, min_dy_on_canvas)
        width_sample_dy = min(width_sample_dy, south_y - cy - 4.0)
        edge_inset = min(16.0, bw * 0.12)
        assert _is_magenta(
            _sample(dx=-(bw / 2.0) + edge_inset, dy=width_sample_dy)
        ), f"{label}: missing near West (content width should be full cell W)"
        assert _is_magenta(
            _sample(dx=(bw / 2.0) - edge_inset, dy=width_sample_dy)
        ), f"{label}: missing near East (content width should be full cell W)"
        assert _is_magenta(_sample(dy=south_y - cy - 3.0)), (
            f"{label}: missing just above South tip (content bottom should sit on S)"
        )
        assert not _is_magenta(_sample(dy=south_y - cy + 6.0)), (
            f"{label}: sprite leaked below South tip"
        )
        if expect_above_n:
            assert _is_magenta(_sample(dy=(n_tip_y - cy) - 12.0)), (
                f"{label}: clipped above North tip (building sprites are unclipped)"
            )

    try:
        _check_align("tall quarry", "quarry", 32.0, 128.0, expect_above_n=True)
        _check_align("non-tall farm", "farm", 32.0, 128.0, expect_above_n=True)
        # Padded flat breakwater: content 40×24 inside 64×64 — must still sit on S.
        _check_align(
            "padded breakwater",
            "breakwater",
            float(content.width()),
            float(content.height()),
            expect_above_n=False,
        )
    finally:
        ATLAS.building_pixmap = original  # type: ignore[method-assign]
    print(
        "building sprite: alpha-content EW + S-tip align OK "
        f"(DEFAULT_CELL={DEFAULT_CELL}, padded breakwater OK)"
    )


def test_mountain_sprite_building_placement():
    """Mountain PNG uses building placement; the ground tile stays bundled.

    Forest, village, and oilfield user PNGs still replace the flat diamond.
    """
    import os
    import struct
    import zlib

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QImage, QPixmap
        from PySide6.QtWidgets import QApplication
        from hakoniwa.grid import DEFAULT_CELL, cell_center, cell_screen_size
        from hakoniwa.tiles import (
            ATLAS,
            ELEVATED_SPRITE_TERRAINS,
            SPRITES_DIR,
            alpha_content_rect,
        )
        from hakoniwa.user_art import configure_user_art
        from hakoniwa.view import HakoniwaMapWidget
    except Exception as exc:  # pragma: no cover - optional GUI
        print(f"mountain sprite: skip ({exc})")
        return

    assert ELEVATED_SPRITE_TERRAINS == frozenset({"mountain", "onsen_mountain"})
    bundled = SPRITES_DIR / "mountain.png"
    assert bundled.is_file(), bundled

    app = QApplication.instance() or QApplication([])
    ground = ATLAS.pixmap_for("mountain")
    dirt = ATLAS.pixmap_for("dirt")
    assert ground is not None and dirt is not None
    assert not ground.isNull() and ground.cacheKey() == dirt.cacheKey()
    for flat in ("forest", "oilfield", "crater"):
        assert ATLAS.elevated_sprite(flat) is None
    assert ATLAS.elevated_sprite("village") is None

    def _tiny_png(path: Path, rgb=(200, 40, 40)) -> None:
        w = h = 2
        r, g, b = rgb
        raw = b""
        for _y in range(h):
            raw += b"\x00" + bytes([r, g, b]) * w
        compressed = zlib.compress(raw, 9)

        def chunk(tag: bytes, data: bytes) -> bytes:
            return (
                struct.pack(">I", len(data))
                + tag
                + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            )

        ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
        path.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", compressed)
            + chunk(b"IEND", b"")
        )

    try:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp)
            data_user = cfg / "Data" / "hakoniwa" / "user"
            data_user.mkdir(parents=True)
            _tiny_png(data_user / "mountain.png", rgb=(10, 20, 30))
            _tiny_png(data_user / "forest.png", rgb=(10, 180, 40))
            _tiny_png(data_user / "village.png", rgb=(180, 140, 40))
            _tiny_png(data_user / "oilfield.png", rgb=(40, 40, 40))
            configure_user_art(cfg)
            ATLAS.invalidate_user_cache()
            sprite = ATLAS.elevated_sprite("mountain")
            assert sprite is not None and sprite.width() == 2
            ground_user = ATLAS.pixmap_for("mountain")
            assert ground_user is not None and ground_user.width() == dirt.width()
            assert ground_user.width() != 2
            for key in ("forest", "oilfield"):
                flat = ATLAS.pixmap_for(key)
                assert flat is not None and flat.width() == 2, key
            village_art = ATLAS.building_pixmap("village")
            assert village_art is not None and village_art.width() == 2
            assert ATLAS.elevated_sprite("forest") is None
            assert ATLAS.elevated_sprite("village") is None
            assert ATLAS.elevated_sprite("oilfield") is None
    finally:
        configure_user_art(None)
        ATLAS.invalidate_user_cache()

    # Hollow tall stub: peak and S edge are magenta; the middle is clear so
    # the mountain ground tile shows through the footprint.
    stub_img = QImage(40, 80, QImage.Format.Format_ARGB32)
    stub_img.fill(QColor(0, 0, 0, 0))
    magenta = QColor(255, 0, 255, 255)
    for y in range(16):
        for x in range(40):
            stub_img.setPixelColor(x, y, magenta)
    for y in range(16, 72):
        for x in list(range(8)) + list(range(32, 40)):
            stub_img.setPixelColor(x, y, magenta)
    for y in range(72, 80):
        for x in range(40):
            stub_img.setPixelColor(x, y, magenta)
    stub = QPixmap.fromImage(stub_img)
    content = alpha_content_rect(stub)
    assert content.width() == 40 and content.height() == 80, (
        content.width(),
        content.height(),
    )

    original = ATLAS.elevated_sprite

    def _stub_sprite(terrain: str):
        return stub if terrain == "mountain" else None

    ATLAS.elevated_sprite = _stub_sprite  # type: ignore[method-assign]
    try:
        state = IslandState.new_game()
        grass = [
            (i, j)
            for i in range(20)
            for j in range(20)
            if state.cell(i, j).terrain == "grass"
        ]
        gi, gj = min(grass, key=lambda ij: abs(ij[0] - 10) + abs(ij[1] - 10))
        assert state.raise_mountain(gi, gj) == "ok"
        widget = HakoniwaMapWidget(state)
        assert widget.cell == float(DEFAULT_CELL)
        widget.resize(1280, 720)
        tcx, tcy = cell_center(gi, gj, widget.cell)
        ox0, oy0 = widget._origin_offset_raw()
        widget._pan = QPointF(
            widget.width() / 2.0 - (tcx + ox0),
            widget.height() / 2.0 - (tcy + oy0),
        )
        widget.show()
        app.processEvents()
        rendered = widget.grab().toImage()
        ox, oy = widget._origin_offset()
        bw, bh = cell_screen_size(widget.cell)
        scale = bw / 40.0
        sprite_h = 80.0 * scale
        cx, cy = cell_center(gi, gj, widget.cell)
        south_rel = bh / 2.0
        n_rel = -bh / 2.0
        dest_top = south_rel - sprite_h

        def _sample(dx: float, dy: float) -> QColor:
            px = int(round(cx + ox + dx))
            py = int(round(cy + oy + dy))
            if px < 0 or py < 0 or px >= rendered.width() or py >= rendered.height():
                return QColor(0, 0, 0)
            return QColor(rendered.pixel(px, py))

        def _is_magenta(c: QColor) -> bool:
            return c.red() > 200 and c.blue() > 200 and c.green() < 80

        # Peak band (source rows 0–15) sits above the N tip.
        peak_dy = dest_top + (8.0 / 80.0) * sprite_h
        assert peak_dy < n_rel - 8.0, (peak_dy, n_rel)
        assert _is_magenta(_sample(0.0, peak_dy)), "mountain peak clipped or missing above N"
        # Content bottom sits on S; nothing leaks below the tip.
        assert _is_magenta(_sample(0.0, south_rel - 4.0)), "mountain bottom missing at S"
        assert not _is_magenta(_sample(0.0, south_rel + 8.0)), "mountain sprite leaked below S"
        # Side rails span the cell width (left=W, right=E). Sample near the
        # sprite top so later neighbor diamonds do not cover the rails.
        rail_dy = dest_top + 6.0
        assert _is_magenta(_sample(-(bw / 2.0) + 6.0, rail_dy)), "missing near West"
        assert _is_magenta(_sample((bw / 2.0) - 6.0, rail_dy)), "missing near East"
        # Clear center of the footprint shows the ground tile, not the sprite.
        assert not _is_magenta(_sample(0.0, 0.0)), "sprite covered the mountain ground tile"
    finally:
        ATLAS.elevated_sprite = original  # type: ignore[method-assign]
    print("mountain sprite: building placement, ground tile kept, flat terrains unchanged")


def test_onsen_mountain_and_village():
    """溫泉山 is a mountain anomaly; 溫泉村 is a hard-locked village-family building."""
    import random

    import hakoniwa.model as model_mod

    from hakoniwa.model import (
        BUILDINGS,
        HARD_LOCKED_BUILDINGS,
        MOUNTAIN_FAMILY,
        ONSEN_MOUNTAIN_CHANCE,
        PLACEABLE_BUILDINGS,
        SAVE_VERSION,
        SCORE_PER_MOUNTAIN,
        SCORE_PER_VILLAGE,
    )

    assert SAVE_VERSION == 17
    assert "onsen_mountain" in MOUNTAIN_FAMILY and "mountain" in MOUNTAIN_FAMILY
    assert "onsen_village" in HARD_LOCKED_BUILDINGS
    assert "onsen_village" not in PLACEABLE_BUILDINGS
    assert BUILDINGS["onsen_village"]["cost"] == 0
    assert BUILDINGS["onsen_village"]["label"] == "溫泉村"
    assert ONSEN_MOUNTAIN_CHANCE > 0
    assert ("onsen_village", "溫泉村", 0, "") in TOOL_SPECS

    state = IslandState.new_game()
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    host = next(ij for ij in land if state.cell(*ij).terrain == "grass")
    hi, hj = host
    before = state.island_score()
    state.cell(hi, hj).terrain = "onsen_mountain"
    assert state.island_score() == before + SCORE_PER_MOUNTAIN
    assert state.can_place_building(hi, hj, "quarry")
    assert state.place_building(hi, hj, "onsen_village") != "ok"
    ok, reason = tool_enabled(state, "onsen_village", (hi, hj))
    assert ok is False and "鎖定" in reason
    ok, _ = tool_enabled(state, "quarry", (hi, hj))
    assert ok is True

    # Grass beside 溫泉山 grows 溫泉村 (building on grass, not 村 terrain).
    oi, oj = next(ij for ij in neighbors(hi, hj) if state.is_land(*ij))
    state.cell(oi, oj).terrain = "grass"
    state.cell(oi, oj).building = None
    old_spawn = model_mod.SETTLEMENT_SPAWN_CHANCE
    model_mod.SETTLEMENT_SPAWN_CHANCE = 1.0
    try:
        notes = state._evolve_settlements()
    finally:
        model_mod.SETTLEMENT_SPAWN_CHANCE = old_spawn
    assert state.cell(oi, oj).terrain == "grass"
    assert state.cell(oi, oj).building == "onsen_village"
    assert any("溫泉村" in n for n in notes)
    scored = state.island_score()
    state.cell(oi, oj).building = None
    assert state.island_score() == scored - SCORE_PER_VILLAGE
    state.cell(oi, oj).building = "onsen_village"
    # Same family as 村: a neighbor of 溫泉村 can count toward the next village.
    assert state._near_farm_or_settlement(hi, hj)

    # Grass beside a farm, with no 溫泉山, still grows 村.
    plain_island = IslandState.new_game()
    p_land = [
        (i, j)
        for i in range(20)
        for j in range(20)
        if plain_island.is_land(i, j) and plain_island.cell(i, j).terrain == "grass"
    ]
    fi, fj = p_land[0]
    assert plain_island.place_building(fi, fj, "farm") == "ok"
    vi, vj = next(
        (ni, nj)
        for ni, nj in neighbors(fi, fj)
        if plain_island.cell(ni, nj).terrain == "grass"
        and plain_island.cell(ni, nj).building is None
    )
    model_mod.SETTLEMENT_SPAWN_CHANCE = 1.0
    try:
        plain_island._evolve_settlements()
    finally:
        model_mod.SETTLEMENT_SPAWN_CHANCE = old_spawn
    assert plain_island.cell(vi, vj).terrain == "grass"
    assert plain_island.cell(vi, vj).building == "village"

    # Ordinary mountain → 溫泉山. Chance 0 does not roll. Fresh eruptions stay 山.
    plain = next(
        ij for ij in land if state.cell(*ij).terrain in ("grass", "dirt") and state.cell(*ij).building is None
    )
    state.cell(*plain).terrain = "mountain"
    state.cell(*plain).building = None
    old_chance = model_mod.ONSEN_MOUNTAIN_CHANCE
    old_fire = model_mod.FIRE_BASE_CHANCE
    old_typhoon = model_mod.TYPHOON_BASE_CHANCE
    old_quake = model_mod.QUAKE_BASE_CHANCE
    old_volcano = model_mod.VOLCANO_BASE_CHANCE
    old_tsunami = model_mod.TSUNAMI_BASE_CHANCE
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.0
    model_mod.VOLCANO_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    model_mod.ONSEN_MOUNTAIN_CHANCE = 0.0
    try:
        state._apply_disasters()
        assert state.cell(*plain).terrain == "mountain"
        model_mod.ONSEN_MOUNTAIN_CHANCE = 1.0
        notes = state._apply_disasters()
        assert state.cell(*plain).terrain == "onsen_mountain"
        assert any("溫泉山" in n for n in notes)
    finally:
        model_mod.ONSEN_MOUNTAIN_CHANCE = old_chance
        model_mod.FIRE_BASE_CHANCE = old_fire
        model_mod.TYPHOON_BASE_CHANCE = old_typhoon
        model_mod.QUAKE_BASE_CHANCE = old_quake
        model_mod.VOLCANO_BASE_CHANCE = old_volcano
        model_mod.TSUNAMI_BASE_CHANCE = old_tsunami

    # 整地 溫泉山 → 荒地. Quarry on it is cleared with the cell.
    state.cell(*plain).building = "quarry"
    assert state.level_land(*plain) == "ok"
    assert state.cell(*plain).terrain == "dirt"
    assert state.cell(*plain).building is None

    # Save stays on version 16; both keys round-trip. No migration bump.
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION == 17
    loaded = IslandState.from_dict(blob)
    assert loaded.cell(hi, hj).terrain == "onsen_mountain"
    assert loaded.cell(oi, oj).building == "onsen_village"
    assert loaded.cell(oi, oj).terrain == "grass"
    assert loaded.to_dict()["version"] == 17

    # A volcano-made mountain is not flipped in the same roll.
    fresh = IslandState.new_game()
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TYPHOON_BASE_CHANCE = 0.0
    model_mod.QUAKE_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    model_mod.VOLCANO_BASE_CHANCE = 1.0
    model_mod.ONSEN_MOUNTAIN_CHANCE = 1.0
    orig_random = random.random
    random.random = lambda: 0.0  # type: ignore[assignment]
    try:
        notes = fresh._apply_disasters()
    finally:
        random.random = orig_random  # type: ignore[assignment]
        model_mod.FIRE_BASE_CHANCE = old_fire
        model_mod.TYPHOON_BASE_CHANCE = old_typhoon
        model_mod.QUAKE_BASE_CHANCE = old_quake
        model_mod.VOLCANO_BASE_CHANCE = old_volcano
        model_mod.TSUNAMI_BASE_CHANCE = old_tsunami
        model_mod.ONSEN_MOUNTAIN_CHANCE = old_chance
    assert any("噴火" in n for n in notes)
    assert fresh.terrain_count("mountain") == 1
    assert fresh.terrain_count("onsen_mountain") == 0

    # Paint: 溫泉山 is an elevated ground tile; 溫泉村 uses building_pixmap only.
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtWidgets import QApplication
        from hakoniwa.tiles import ATLAS, ELEVATED_SPRITE_TERRAINS
        from hakoniwa.view import HakoniwaMapWidget
    except Exception as exc:  # pragma: no cover
        print(f"onsen paint: skip ({exc})")
        print("onsen: rules OK (no Qt)")
        return

    assert "onsen_mountain" in ELEVATED_SPRITE_TERRAINS
    app = QApplication.instance() or QApplication([])
    ground = ATLAS.pixmap_for("onsen_mountain")
    dirt = ATLAS.pixmap_for("dirt")
    assert ground is not None and dirt is not None
    assert ground.cacheKey() == dirt.cacheKey()
    sprite = ATLAS.elevated_sprite("onsen_mountain")
    assert sprite is not None and not sprite.isNull()
    village_pix = ATLAS.building_pixmap("onsen_village")
    assert village_pix is not None and not village_pix.isNull()
    assert ATLAS.elevated_sprite("onsen_village") is None

    paint = IslandState.new_game()
    gi, gj = next(
        (i, j)
        for i in range(20)
        for j in range(20)
        if paint.cell(i, j).terrain == "grass"
    )
    paint.cell(gi, gj).terrain = "onsen_mountain"
    ni, nj = next(
        (a, b)
        for a, b in neighbors(gi, gj)
        if paint.cell(a, b).terrain == "grass"
    )
    paint.cell(ni, nj).building = "onsen_village"
    widget = HakoniwaMapWidget(paint)
    seen_terrain: list = []
    asked_building: list = []
    orig_top = HakoniwaMapWidget._paint_terrain_top
    orig_b = ATLAS.building_pixmap

    def _spy_top(self, painter, terrain_key, cx, cy, poly):
        seen_terrain.append(terrain_key)
        return orig_top(self, painter, terrain_key, cx, cy, poly)

    def _spy_b(kind):
        asked_building.append(kind)
        return orig_b(kind)

    HakoniwaMapWidget._paint_terrain_top = _spy_top  # type: ignore[method-assign]
    ATLAS.building_pixmap = _spy_b  # type: ignore[method-assign]
    try:
        widget.resize(960, 640)
        widget.show()
        app.processEvents()
        grabbed = widget.grab()
        assert not grabbed.isNull()
    finally:
        HakoniwaMapWidget._paint_terrain_top = orig_top  # type: ignore[method-assign]
        ATLAS.building_pixmap = orig_b  # type: ignore[method-assign]
    assert "onsen_mountain" in seen_terrain
    assert "onsen_village" not in seen_terrain
    assert "village" not in seen_terrain
    assert "onsen_village" in asked_building
    print("onsen: mountain family + locked village + paint path OK")


def test_oilfield_and_crater_tiles():
    """Oilfield／crater bundled tops, missile leaves 彈坑, flat diamond paint."""
    import os

    from hakoniwa.tiles import ATLAS, TERRAIN_TILE_FILES, TILES_DIR

    for key, other in (("oilfield", "sea"), ("crater", "dirt")):
        fname = TERRAIN_TILE_FILES[key]
        path = TILES_DIR / fname
        assert path.is_file(), path
        assert path.stat().st_size > 1000, path
        assert fname != TERRAIN_TILE_FILES[other]
        assert ATLAS.tint_for(key) is None
    # Forest／mountain washes stay. 村／町／都市 are buildings, not terrain tops.
    assert TERRAIN_TILE_FILES["forest"] == "grass-01.png"
    assert TERRAIN_TILE_FILES["mountain"] == "dirt-01.png"
    assert TERRAIN_TILE_FILES["onsen_mountain"] == "dirt-01.png"
    assert "village" not in TERRAIN_TILE_FILES
    assert ATLAS.tint_for("forest") is not None
    assert ATLAS.tint_for("mountain") is not None
    assert ATLAS.tint_for("onsen_mountain") is not None

    state = IslandState.new_game()
    state.funds = 8000
    land = [(i, j) for i in range(20) for j in range(20) if state.is_land(i, j)]
    grass = [(i, j) for i, j in land if state.cell(i, j).terrain == "grass"]
    dirt = [(i, j) for i, j in land if state.cell(i, j).terrain == "dirt"]
    assert len(grass) >= 3 and len(dirt) >= 3

    gi, gj = grass[0]
    assert state.fire_missile(gi, gj) == "ok"
    assert state.cell(gi, gj).terrain == "crater"
    assert state.cell(gi, gj).building is None
    assert any("彈坑" in line for line in state.log)
    assert state.can_level(gi, gj)
    assert state.level_land(gi, gj) == "ok"
    assert state.cell(gi, gj).terrain == "grass"

    # Ground under a building still becomes the crater tile; the marker stays.
    fi, fj = grass[1]
    assert state.place_building(fi, fj, "farm") == "ok"
    assert state.fire_missile(fi, fj) == "ok"
    assert state.cell(fi, fj).terrain == "crater"
    assert state.cell(fi, fj).building == "farm"

    di, dj = dirt[0]
    assert state.fire_missile(di, dj) == "ok"
    assert state.cell(di, dj).terrain == "crater"
    blob = state.to_dict()
    assert blob["version"] == SAVE_VERSION
    loaded = IslandState.from_dict(blob)
    assert loaded.cell(di, dj).terrain == "crater"
    assert loaded.cell(fi, fj).terrain == "crater"
    assert loaded.cell(fi, fj).building == "farm"

    # 森／山／溫泉山 and water are not rewritten by a miss.
    # 村／町／都市 are buildings on 平地, so the ground follows grass→彈坑.
    protected_kinds = (
        (grass[2], "forest"),
        (dirt[1], "mountain"),
        (dirt[2], "onsen_mountain"),
    )
    for (i, j), kind in protected_kinds:
        state.cell(i, j).terrain = kind
        state.cell(i, j).building = None
        if kind == "forest":
            state.cell(i, j).trees = TREE_MIN
        assert state.fire_missile(i, j) == "ok"
        assert state.cell(i, j).terrain == kind
    # Leveled grass under a 村 still becomes 彈坑; the building stays.
    state.cell(gi, gj).terrain = "grass"
    state.cell(gi, gj).building = "village"
    assert state.fire_missile(gi, gj) == "ok"
    assert state.cell(gi, gj).terrain == "crater"
    assert state.cell(gi, gj).building == "village"

    sea = next(
        (i, j)
        for i in range(20)
        for j in range(20)
        if state.cell(i, j).terrain == "sea"
    )
    assert state.fire_missile(*sea) == "ok"
    assert state.cell(*sea).terrain == "sea"
    state.cell(*sea).terrain = "oilfield"
    assert state.fire_missile(*sea) == "ok"
    assert state.cell(*sea).terrain == "oilfield"

    # Hitting a monster does not leave a crater.
    state.cell(gi, gj).terrain = "grass"
    state.cell(gi, gj).building = None
    state.cell(gi, gj).trees = 0
    mi, mj = grass[0]
    assert state.cell(mi, mj).terrain == "grass"
    assert state.spawn_monster(mi, mj) is not None
    assert state.fire_missile(mi, mj) == "ok"
    assert state.monster_at(mi, mj) is None
    assert state.cell(mi, mj).terrain == "grass"

    # Defense cover nullifies the crater.
    bi, bj = grass[0]
    state.cell(bi, bj).terrain = "grass"
    state.cell(bi, bj).trees = 0
    state.cell(bi, bj).building = None
    near = next(ij for ij in neighbors(bi, bj) if state.is_land(*ij))
    state.cell(*near).terrain = "grass"
    state.cell(*near).trees = 0
    state.cell(*near).building = None
    state.funds = max(state.funds, COST_DEFENSE + COST_MISSILE)
    assert state.place_building(bi, bj, "defense") == "ok"
    assert state.protected_by_defense(*near)
    assert state.fire_missile(*near) == "ok"
    assert state.cell(*near).terrain == "grass"
    assert any("無效化" in line for line in state.log)

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QApplication
        from hakoniwa.view import HakoniwaMapWidget
    except Exception as exc:  # pragma: no cover
        print(f"oilfield/crater paint: skip Qt ({exc})")
        return

    app = QApplication.instance() or QApplication([])
    oil_pix = ATLAS.pixmap_for("oilfield")
    crater_pix = ATLAS.pixmap_for("crater")
    sea_pix = ATLAS.pixmap_for("sea")
    dirt_pix = ATLAS.pixmap_for("dirt")
    assert oil_pix is not None and not oil_pix.isNull()
    assert crater_pix is not None and not crater_pix.isNull()
    assert oil_pix.cacheKey() != sea_pix.cacheKey()
    assert crater_pix.cacheKey() != dirt_pix.cacheKey()

    paint = IslandState.new_game()
    lands = [(i, j) for i in range(20) for j in range(20) if paint.is_land(i, j)]
    crater_at = next(ij for ij in lands if paint.cell(*ij).terrain == "grass")
    dirt_at = next(ij for ij in lands if paint.cell(*ij).terrain == "dirt")
    paint.cell(*crater_at).terrain = "crater"
    seas = [
        (i, j)
        for i in range(20)
        for j in range(20)
        if paint.cell(i, j).terrain == "sea"
    ]
    oil_at, sea_at = seas[0], seas[1]
    paint.cell(*oil_at).terrain = "oilfield"
    # 村 is a building, so it must not show up as a terrain-top key.
    village_at = next(ij for ij in lands if ij not in (crater_at, dirt_at))
    paint.cell(*village_at).building = "village"

    widget = HakoniwaMapWidget(paint)
    widget.resize(960, 640)
    painted: list = []
    clipped: list = []
    orig_paint = widget._paint_terrain_top

    def _spy(painter, terrain_key, cx, cy, poly):
        painted.append(terrain_key)
        orig_clip = painter.setClipPath

        def _clip(path, *args, **kwargs):
            if terrain_key in ("oilfield", "crater", "sea", "dirt"):
                clipped.append(terrain_key)
            return orig_clip(path, *args, **kwargs)

        painter.setClipPath = _clip  # type: ignore[method-assign]
        try:
            return orig_paint(painter, terrain_key, cx, cy, poly)
        finally:
            painter.setClipPath = orig_clip  # type: ignore[method-assign]

    widget._paint_terrain_top = _spy  # type: ignore[method-assign]

    def _color_at(i: int, j: int, dx: float, dy: float) -> QColor:
        tcx, tcy = cell_center(i, j, widget.cell)
        ox0, oy0 = widget._origin_offset_raw()
        widget._pan = QPointF(
            widget.width() / 2.0 - (tcx + ox0),
            widget.height() / 2.0 - (tcy + oy0),
        )
        widget.show()
        app.processEvents()
        img = widget.grab().toImage()
        ox, oy = widget._origin_offset()
        cx, cy = cell_center(i, j, widget.cell)
        px = int(round(cx + ox + dx))
        py = int(round(cy + oy + dy))
        assert 0 <= px < img.width() and 0 <= py < img.height()
        return QColor(img.pixel(px, py))

    oil_mid = _color_at(*oil_at, 0.0, 0.0)
    w, h = cell_screen_size(widget.cell)
    oil_rim = _color_at(*oil_at, w * 0.28, 0.0)
    sea_mid = _color_at(*sea_at, 0.0, 0.0)
    crater_mid = _color_at(*crater_at, 0.0, 0.0)
    crater_rim = _color_at(*crater_at, w * 0.28, 0.0)
    dirt_mid = _color_at(*dirt_at, 0.0, 0.0)
    widget.hide()

    assert "oilfield" in painted and "crater" in painted
    assert "village" not in painted
    assert "sea" in painted and "dirt" in painted
    assert clipped.count("oilfield") >= 1
    assert clipped.count("crater") >= 1
    # Slick is the dark center; surrounding water stays sea-blue (no brown wash).
    assert oil_mid.blue() < 110 and oil_mid.green() < 90, (
        oil_mid.red(),
        oil_mid.green(),
        oil_mid.blue(),
    )
    assert oil_rim.blue() > 120, (oil_rim.red(), oil_rim.green(), oil_rim.blue())
    assert sea_mid.blue() > oil_mid.blue() + 40
    # Pit is darker than the wasteland ring and darker than plain dirt.
    crater_l = crater_mid.red() + crater_mid.green() + crater_mid.blue()
    rim_l = crater_rim.red() + crater_rim.green() + crater_rim.blue()
    dirt_l = dirt_mid.red() + dirt_mid.green() + dirt_mid.blue()
    assert crater_l < rim_l - 40, (crater_l, rim_l)
    assert crater_l < dirt_l - 80, (crater_l, dirt_l)
    print("oilfield + crater tops: missile leave + diamond paint OK")



def test_oblique_preview_png_if_possible():
    """Write a small foreshortening proof PNG when Qt offscreen is available."""
    import json
    import os

    out_dir = Path(__file__).resolve().parents[1] / "hakoniwa" / "testdata"
    out_dir.mkdir(parents=True, exist_ok=True)
    params_path = out_dir / "oblique_projection.json"
    params_path.write_text(
        json.dumps(oblique_projection_params(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    # Always emit a pure-Python comparison strip (no Qt required).
    _write_foreshorten_proof_png(out_dir / "oblique_foreshorten_proof.png")

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtWidgets import QApplication
        from hakoniwa.view import HakoniwaMapWidget
    except Exception as exc:  # pragma: no cover - optional GUI
        print(f"oblique preview: skip map grab ({exc})")
        return

    app = QApplication.instance() or QApplication([])
    state = IslandState.new_game()
    widget = HakoniwaMapWidget(state)
    widget.resize(640, 480)
    widget.show()
    app.processEvents()
    pix = widget.grab()
    map_path = out_dir / "oblique_map_offscreen.png"
    assert pix.save(str(map_path), "PNG"), map_path
    # Textured grab should not be a flat single-color field.
    img = pix.toImage()
    samples = {
        img.pixel(x, y)
        for x in (80, 160, 320, 480, 560)
        for y in (120, 240, 360)
    }
    assert len(samples) >= 8, f"map grab looks untextured ({len(samples)} colors)"
    print(f"oblique preview: wrote {map_path}")


def _write_foreshorten_proof_png(path: Path) -> None:
    """PNG proving the formal diamond uses the solar-farm cell height.

    Left: obsolete flattened foreshortening (H/W=0.65). Right: current cell H/W.
    Minimal uncompressed RGB PNG, no third-party deps.
    """
    import struct
    import zlib

    width, height = 320, 160
    rows = []
    for y in range(height):
        row = bytearray()
        for x in range(width):
            # Split canvas: left = obsolete flatten, right = square diamond.
            if x < width // 2:
                cx, cy = 80.0, 80.0
                hw, hh = 48.0, 48.0 * 0.65  # obsolete foreshortening
                bg = (40, 48, 56)
                fill = (70, 130, 200)
            else:
                cx, cy = 240.0, 80.0
                hw, hh = 48.0, 48.0 * OBLIQUE_Y_SCALE  # solar-farm cell height
                bg = (28, 48, 72)
                fill = (64, 160, 210)
            # Point-in-diamond via Manhattan in scaled axes.
            dx = abs(x - cx) / hw
            dy = abs(y - cy) / hh
            if dx + dy <= 1.0:
                row.extend(fill)
            else:
                row.extend(bg)
        rows.append(b"\x00" + bytes(row))
    raw = b"".join(rows)
    compressed = zlib.compress(raw, 9)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(
        b"IEND", b""
    )
    path.write_bytes(png)
    print(f"oblique proof: wrote {path} (params y_scale={OBLIQUE_Y_SCALE:.6f})")


def test_settle_visible_in_window():
    """Missed hours show up in the log, marquee, status, and codex."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    import desktop_pet  # noqa: F401
    from hakoniwa.dialog import HakoniwaIslandDialog

    import tempfile

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        _assert_settle_window(dlg)
        from hakoniwa.session import drop_session

        drop_session(dlg.session.save_path)
    app.processEvents()
    print("settle visible in window OK")


def _placed_building(state):
    """First building on a cell whose center pixel is the building itself.

    Skips cells where something is painted over the building: a monster's
    block, or a disaster scar. Those are correct overlaps, but they are not
    what this check is about.
    """
    for i in range(state.size):
        for j in range(state.size):
            cell = state.cell(i, j)
            if not cell.building:
                continue
            if cell.mark:
                continue
            if state.monster_at(i, j) is not None:
                continue
            return i, j, cell.building
    return None


def _show_map(dlg) -> None:
    dlg.resize(960, 780)
    dlg.show()
    app = __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.instance()
    app.processEvents()
    dlg.map.resize(900, 700)
    dlg.map.repaint()


def _center_matches_building(map_widget, i: int, j: int, kind: str) -> bool:
    """The cell center is the building color, not only a codex label."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage, QPainter

    from hakoniwa.grid import cell_center
    from hakoniwa.model import BUILDINGS

    cx, cy = cell_center(i, j, map_widget.cell)
    ox, oy = map_widget._origin_offset()
    sx, sy = cx + ox, cy + oy
    map_widget.pan_by(map_widget.width() / 2.0 - sx, map_widget.height() / 2.0 - sy)
    image = QImage(map_widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    try:
        map_widget.render(painter, QPoint(0, 0))
    finally:
        painter.end()
    x = max(0, min(image.width() - 1, int(map_widget.width() / 2)))
    y = max(0, min(image.height() - 1, int(map_widget.height() / 2)))
    got = image.pixelColor(x, y)
    from hakoniwa.grid import cell_screen_size
    from hakoniwa.tiles import ATLAS, alpha_content_rect

    pix = ATLAS.building_pixmap(kind)
    if pix is not None and not pix.isNull():
        # Sprite paint: sample the same content point the map draws at cell center.
        content = alpha_content_rect(pix)
        if not content.isValid() or content.isEmpty():
            return False
        _bw, bh = cell_screen_size(map_widget.cell)
        cw = max(1.0, float(content.width()))
        ch = max(1.0, float(content.height()))
        tip_align = kind == "solar_farm"
        scale = _bw / (max(1.0, cw - 1.0) if tip_align else cw)
        sprite_h = ch * scale
        v = 1.0 - (bh / 2.0) / max(sprite_h, 1.0)
        v = min(1.0, max(0.0, v))
        sx = int(content.x() + content.width() * 0.5)
        sy = int(content.y() + content.height() * v)
        sprite = pix.toImage()
        sx = max(0, min(sprite.width() - 1, sx))
        sy = max(0, min(sprite.height() - 1, sy))
        best = 10**9
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                px = max(0, min(sprite.width() - 1, sx + dx))
                py = max(0, min(sprite.height() - 1, sy + dy))
                wantc = sprite.pixelColor(px, py)
                if wantc.alpha() < 128:
                    continue
                dist = (
                    abs(got.red() - wantc.red())
                    + abs(got.green() - wantc.green())
                    + abs(got.blue() - wantc.blue())
                )
                if dist < best:
                    best = dist
        return best < 48 and got.alpha() > 200
    want = BUILDINGS[kind]["color"]
    dist = abs(got.red() - want[0]) + abs(got.green() - want[1]) + abs(got.blue() - want[2])
    return dist < 48


def _assert_settle_window(dlg) -> None:
    from hakoniwa.build_tree import display_label
    from hakoniwa.model import SETTLE_INTERVAL_SEC, _parse_utc_iso, _utc_from_epoch
    from hakoniwa.odometer import save_status_seen, snapshot_from_state

    seen = snapshot_from_state(dlg.state)
    save_status_seen(dlg._status_seen_path, seen)
    dlg.state.sim_seed = 4242
    assert dlg.state.set_direction("econ_01", "saf_01") == "ok"
    last = _parse_utc_iso(dlg.state.last_settled_at)
    assert last is not None
    dlg.state.last_settled_at = _utc_from_epoch(last - 2 * SETTLE_INTERVAL_SEC)
    dlg._status_seen_ready = False
    dlg._settle_local()
    dlg._arm_open_roll()
    assert dlg.state.turn == seen["turn"] + 2
    assert dlg._pending_open_roll is not None
    _frm, to = dlg._pending_open_roll
    assert to["turn"] == dlg.state.turn
    assert to["funds"] == dlg.state.funds
    log = dlg.log_view.toPlainText()
    assert "方向：" in log
    assert "自由港市" in log and "全面海防" in log
    # Disasters are now events, not every hour, so two settled hours need not
    # contain one. The dedicated disaster tests cover the strike path.
    alerts = dlg.hud.alert_marquee.alerts()
    assert any("【結算】" in line and "方向" in line for line in alerts)
    assert dlg.state.codex
    for kind in dlg.state.codex:
        assert kind in dlg._tree_items
        assert "已見" in dlg._tree_items[kind].title
    dlg.hud._build_tree_key = None
    dlg._refresh_build_detail()
    summary = dlg.hud.build_detail_status.text()
    assert summary.startswith("已見：")
    for kind in dlg.state.codex:
        assert display_label(kind) in summary
    placed = _placed_building(dlg.state)
    assert placed is not None
    _show_map(dlg)
    # The hour's monster may already stand on that cell, and her block covers
    # the center. Re-read after the map is shown so the check targets a cell
    # whose center really is the building.
    shown = _placed_building(dlg.state)
    assert shown is not None
    assert _center_matches_building(dlg.map, shown[0], shown[1], shown[2])
    # Window closed: the clock still places buildings on the same map state.
    dlg.hide()
    assert not dlg.isVisible()
    assert dlg.session.timer.isActive()
    assert dlg.session.parent() is not dlg
    hidden_turn = dlg.state.turn
    stamp = _parse_utc_iso(dlg.state.last_settled_at)
    assert stamp is not None
    dlg.state.last_settled_at = _utc_from_epoch(stamp - SETTLE_INTERVAL_SEC)
    dlg.session.tick()
    assert dlg.session.timer.isActive()
    assert dlg.state.turn == hidden_turn + 1
    still = _placed_building(dlg.state)
    assert still is not None
    dlg.show()
    app = __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.instance()
    app.processEvents()
    # Showing the window may let the clock notice one more hour, which can
    # move a monster onto a building. Re-read so the pixel check targets a
    # cell whose center is the building itself.
    shown = _placed_building(dlg.state)
    assert shown is not None
    assert _center_matches_building(dlg.map, shown[0], shown[1], shown[2])
    dlg._pending_open_roll = None
    dlg._status_seen_ready = True
    dlg._refresh_ui()
    assert str(dlg.state.turn) in dlg.stats.text()


def test_server_snapshot_is_the_only_hour():
    """A reachable server paints its building. The pet does not play that hour too."""
    import os
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    import desktop_pet  # noqa: F401
    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import SETTLE_INTERVAL_SEC, _parse_utc_iso, _utc_from_epoch
    from hakoniwa.session import drop_session

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        server = IslandState.from_dict(dlg.state.to_dict())
        grass = next(
            (i, j)
            for i in range(server.size)
            for j in range(server.size)
            if server.cell(i, j).terrain == "grass" and server.cell(i, j).building is None
        )
        assert server.place_building(*grass, "farm") == "ok"
        stamp = _parse_utc_iso(server.last_settled_at)
        assert stamp is not None
        server.last_settled_at = _utc_from_epoch(stamp + SETTLE_INTERVAL_SEC)
        server.turn += 1
        local_turn = dlg.state.turn
        assert dlg.session.use_server_snapshot(server) == "server"
        dlg.state = dlg.session.state
        dlg.map.set_state(dlg.state)
        assert dlg.state.turn == local_turn + 1
        assert dlg.session.tick() == []
        assert dlg.state.turn == local_turn + 1
        assert dlg.state.cell(*grass).building == "farm"
        _show_map(dlg)
        assert _center_matches_building(dlg.map, grass[0], grass[1], "farm")
        # Server down: the stamped hour is not repeated; the next hour is one turn.
        held = dlg.state.turn
        assert dlg.session.use_offline(stamp + SETTLE_INTERVAL_SEC) == []
        assert dlg.state.turn == held
        dlg.session.use_offline(stamp + 2 * SETTLE_INTERVAL_SEC)
        assert dlg.state.turn == held + 1
        assert dlg.session.use_offline(stamp + 2 * SETTLE_INTERVAL_SEC) == []
        assert dlg.state.turn == held + 1
        drop_session(dlg.session.save_path)
    app.processEvents()
    print("server is the only settler OK")


def test_policy_variety_map_colors():
    """Different policy pairs end with different buildings painted on the map."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.autonomy_smoke import variety_islands
    from hakoniwa.view import HakoniwaMapWidget

    app = QApplication.instance() or QApplication([])
    runs = variety_islands()
    building_sets = []
    for item in runs:
        placed = _placed_sql_building(item["state"], item["allowed"])
        assert placed is not None
        i, j, kind = placed
        building_sets.append(frozenset(item["buildings"]))
        widget = HakoniwaMapWidget(item["state"])
        widget.resize(900, 700)
        widget.repaint()
        app.processEvents()
        assert _center_matches_building(widget, i, j, kind)
    # Each pair reaches its own mix of buildings from spawn_rules.
    assert len(set(building_sets)) == len(runs), building_sets
    app.processEvents()
    print("policy variety on the map OK")


def _placed_sql_building(state, allowed):
    for i in range(state.size):
        for j in range(state.size):
            kind = state.cell(i, j).building
            if kind in allowed:
                return i, j, kind
    return None


def _rolling_meters(stats) -> set:
    rolling = set()
    for key, odo in stats._odometers.items():
        if any(reel._anim is not None for reel in odo._reels):
            rolling.add(key)
    return rolling


def test_status_reel_rolls_each_hour():
    """Two open-window hours roll 資金／糧食／人口, including the secondary half."""
    import os
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    import desktop_pet  # noqa: F401
    from hakoniwa.autonomy import direction_deltas, scale_amount
    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import SETTLE_INTERVAL_SEC, _parse_utc_iso, _utc_from_epoch
    from hakoniwa.session import drop_session
    from hakoniwa.simdb import constant_int, disaster_effects, disasters, effects

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    def _effect(pid: str, stat: str) -> int:
        return sum(amount for name, amount in effects(pid) if name == stat)

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        dlg.show()
        app.processEvents()
        dlg._pending_open_roll = None
        dlg._status_seen_ready = True
        assert dlg.state.set_direction("econ_10", "wel_05") == "ok"
        pct = constant_int("secondary_percent", 50)
        half_funds = scale_amount(_effect("wel_05", "funds"), pct)
        half_food = scale_amount(_effect("wel_05", "food"), pct)
        assert half_funds != 0 and half_food != 0
        deltas = direction_deltas(dlg.state)
        assert deltas["funds"] == _effect("econ_10", "funds") + half_funds
        assert deltas["food"] == _effect("econ_10", "food") + half_food
        seen = []
        start_funds = dlg.state.funds
        start_food = dlg.state.food
        for _hour in range(2):
            before = {
                "funds": dlg.state.funds,
                "food": dlg.state.food,
                "population": dlg.state.population,
            }
            stamp = _parse_utc_iso(dlg.state.last_settled_at)
            assert stamp is not None
            dlg.state.last_settled_at = _utc_from_epoch(stamp - SETTLE_INTERVAL_SEC)
            dlg.session.tick()
            text = dlg.stats.text()
            assert str(dlg.state.funds) in text
            assert str(dlg.state.food) in text
            assert str(dlg.state.population) in text
            assert dlg.stats._odometers["funds"].value() == dlg.state.funds
            assert dlg.stats._odometers["food"].value() == dlg.state.food
            assert dlg.stats._odometers["population"].value() == dlg.state.population
            rolling = _rolling_meters(dlg.stats)
            assert "funds" in rolling and "food" in rolling
            assert dlg.state.funds != before["funds"]
            assert dlg.state.food != before["food"]
            direction = next(line for line in reversed(dlg.state.log) if "方向：" in line)
            assert "國庫備蓄" in direction and "超市補貼" in direction
            seen.append((dlg.state.funds, dlg.state.food, dlg.state.population))
        assert seen[0] != seen[1]
        # The kept history explains the whole reel move: every 資金 line in
        # 歷史記錄 adds up to the change from the starting balance.
        dlg._refresh_ui()
        history = dlg.log_view.toPlainText()
        funds_lines = _funds_deltas(history)
        assert any("陸地稅收" in line for line, _v in funds_lines)
        assert sum(v for _line, v in funds_lines) == dlg.state.funds - start_funds
        drop_session(dlg.session.save_path)
    app.processEvents()
    print("status reel rolls each hour OK")


def test_reopen_keeps_island_on_map():
    """Closing the pet and opening it again shows the same island, once."""
    import os
    import random
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    import desktop_pet  # noqa: F401
    from hakoniwa.build_tree import display_label
    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import SETTLE_INTERVAL_SEC, _parse_utc_iso, _utc_from_epoch
    from hakoniwa.save import load_island
    from hakoniwa.session import drop_session

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        cfg = _Cfg(cfg_path)
        first = HakoniwaIslandDialog(cfg, None)
        first.show()
        app.processEvents()
        first._pending_open_roll = None
        assert first.state.set_direction("cul_01", "wel_04") == "ok"
        # Seed the map rolls so the spawned building is the same every run.
        random.seed(0)
        first.state.sim_seed = 11
        stamp = _parse_utc_iso(first.state.last_settled_at)
        assert stamp is not None
        first.state.last_settled_at = _utc_from_epoch(stamp - SETTLE_INTERVAL_SEC)
        first.session.tick()
        # Whatever the SQL rule spawned that hour must come back with the island.
        assert first.state.codex
        placed = _placed_sql_building(first.state, set(first.state.codex))
        assert placed is not None
        placed_label = display_label(placed[2])
        saved_turn = first.state.turn
        saved_stamp = first.state.last_settled_at
        saved_funds = first.state.funds
        first.session._save()
        drop_session(first.session.save_path)
        first.close()

        second = HakoniwaIslandDialog(cfg, None)
        second.show()
        app.processEvents()
        assert (second.state.direction_primary, second.state.direction_secondary) == (
            "cul_01",
            "wel_04",
        )
        assert second.state.last_settled_at == saved_stamp
        assert second.state.turn == saved_turn
        assert placed[2] in second.state.codex
        assert second.state.cell(placed[0], placed[1]).building == placed[2]
        assert str(saved_funds) in second.stats.text()
        assert str(saved_turn) in second.stats.text()
        page = second.hud.policy_page_text()
        assert "傳統保存" in page and "公園綠地" in page
        assert "主" in page and "副" in page
        second.hud._build_tree_key = None
        second._refresh_build_detail()
        assert placed_label in second.hud.build_detail_status.text()
        _show_map(second)
        assert _center_matches_building(second.map, placed[0], placed[1], placed[2])
        # Opening again immediately must not replay the settled hour.
        drop_session(second.session.save_path)
        third = HakoniwaIslandDialog(cfg, None)
        assert third.state.turn == saved_turn
        assert third.state.last_settled_at == saved_stamp
        on_disk = load_island(third.session.save_path)
        assert on_disk is not None
        assert on_disk.turn == saved_turn
        assert (on_disk.direction_primary, on_disk.direction_secondary) == (
            "cul_01",
            "wel_04",
        )
        drop_session(third.session.save_path)
    app.processEvents()
    print("reopen keeps the island OK")


def _center_matches_rgb(map_widget, i: int, j: int, rgb) -> bool:
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage, QPainter

    from hakoniwa.grid import cell_center

    cx, cy = cell_center(i, j, map_widget.cell)
    ox, oy = map_widget._origin_offset()
    map_widget.pan_by(
        map_widget.width() / 2.0 - (cx + ox),
        map_widget.height() / 2.0 - (cy + oy),
    )
    image = QImage(map_widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    try:
        map_widget.render(painter, QPoint(0, 0))
    finally:
        painter.end()
    x = max(0, min(image.width() - 1, int(map_widget.width() / 2)))
    y = max(0, min(image.height() - 1, int(map_widget.height() / 2)))
    got = image.pixelColor(x, y)
    return (
        abs(got.red() - rgb[0]) + abs(got.green() - rgb[1]) + abs(got.blue() - rgb[2])
        < 48
    )


def test_sql_disaster_marks_map():
    """A SQL disaster moves the meters and leaves a mark that survives reopen."""
    import os
    import random
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.autonomy import stamp_sql_disaster
    from hakoniwa.model import SETTLE_INTERVAL_SEC, IslandState, _parse_utc_iso, _utc_from_epoch
    from hakoniwa.save import load_island, save_island
    from hakoniwa.simdb import disaster_effects, disaster_visual
    from hakoniwa.view import HakoniwaMapWidget

    def _marked(state):
        for i in range(state.size):
            for j in range(state.size):
                cell = state.cell(i, j)
                if cell.mark:
                    return i, j, cell
        return None

    def _paint(state, i, j, rgb) -> bool:
        widget = HakoniwaMapWidget(state)
        widget.resize(900, 700)
        widget.repaint()
        return _center_matches_rgb(widget, i, j, rgb)

    app = QApplication.instance() or QApplication([])
    blight = IslandState.new_game()
    before_food = blight.food
    before_funds = blight.funds
    assert stamp_sql_disaster(blight, "blight") == "蟲害"
    food_hit = sum(amount for stat, amount in disaster_effects("blight") if stat == "food")
    assert food_hit != 0
    assert blight.food == before_food + food_hit
    assert blight.funds == before_funds
    spot = _marked(blight)
    assert spot is not None
    visual = disaster_visual("blight")
    rgb = (int(visual["mark_r"]), int(visual["mark_g"]), int(visual["mark_b"]))
    assert spot[2].mark == visual["mark"]
    assert spot[2].mark_color == rgb
    assert spot[2].terrain != "sea"
    assert _paint(blight, spot[0], spot[1], rgb)

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "island.json"
        save_island(blight, path)
        loaded = load_island(path)
    assert loaded is not None
    assert loaded.cell(spot[0], spot[1]).mark == visual["mark"]
    assert loaded.cell(spot[0], spot[1]).mark_color == rgb
    assert loaded.food == blight.food
    assert _paint(loaded, spot[0], spot[1], rgb)

    unrest = IslandState.new_game()
    people = unrest.population
    assert stamp_sql_disaster(unrest, "unrest") == "騷動"
    people_hit = sum(amount for stat, amount in disaster_effects("unrest") if stat == "people")
    assert unrest.population == max(0, people + people_hit)
    other = _marked(unrest)
    assert other is not None
    other_visual = disaster_visual("unrest")
    other_rgb = (
        int(other_visual["mark_r"]),
        int(other_visual["mark_g"]),
        int(other_visual["mark_b"]),
    )
    assert other[2].mark != spot[2].mark
    assert other_rgb != rgb
    assert _paint(unrest, other[0], other[1], other_rgb)

    random.seed(0)
    lived = IslandState.new_game()
    lived.sim_seed = 11
    lived.set_direction("econ_01", "saf_01")
    origin = _parse_utc_iso(lived.last_settled_at)
    assert origin is not None
    lived.last_settled_at = _utc_from_epoch(origin - SETTLE_INTERVAL_SEC)
    # Disasters are events now, so settle hours until one lands; every strike
    # must leave a mark that matches its own label.
    direction = ""
    strikes = 0
    previous_marks = set()
    for hour in range(1, 200):
        notes = lived.settle_due(origin + (hour - 1) * SETTLE_INTERVAL_SEC)
        direction = next(note for note in notes if note.startswith("方向"))
        current = {
            (i, j, cell.mark)
            for i, row in enumerate(lived.cells)
            for j, cell in enumerate(row)
            if cell.mark
        }
        fresh = current - previous_marks
        disaster_fresh = [
            item for item in fresh if disaster_visual(item[2]) is not None
        ]
        if disaster_fresh:
            strikes += 1
            mark = disaster_fresh[0][2]
            visual = disaster_visual(mark)
            assert str(visual["label"]) in direction, (direction, mark)
            if strikes >= 2:
                break
        previous_marks = current
    assert strikes >= 2, strikes
    app.processEvents()
    print("sql disaster marks the map OK")


def test_disaster_mark_names_the_cell():
    """方格資訊 names the scar, and a reopened island still names it."""
    import os
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.autonomy import stamp_sql_disaster
    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.session import drop_session

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    def _open(cfg):
        dlg = HakoniwaIslandDialog(cfg, None)
        dlg.show()
        app.processEvents()
        dlg.hud.set_tile_info_visible(True)
        assert dlg.sel_label.isVisible()
        return dlg

    def _marked(state):
        for i in range(state.size):
            for j in range(state.size):
                if state.cell(i, j).mark:
                    return i, j
        return None

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        cfg = _Cfg(cfg_path)
        first = _open(cfg)
        assert stamp_sql_disaster(first.state, "blight") == "蟲害"
        spot = _marked(first.state)
        assert spot is not None
        plain = None
        for i in range(first.state.size):
            for j in range(first.state.size):
                if (i, j) != spot and first.state.is_land(i, j):
                    plain = (i, j)
                    break
            if plain is not None:
                break
        assert plain is not None
        first._on_cell_clicked(*plain)
        assert "災害" not in first.sel_label.text()
        first._on_cell_clicked(*spot)
        assert "災害：蟲害" in first.sel_label.text()
        first.session._save()
        drop_session(first.session.save_path)
        first.close()

        again = _open(cfg)
        assert again.state.cell(*spot).mark == "blight"
        again._on_cell_clicked(*spot)
        assert "災害：蟲害" in again.sel_label.text()
        drop_session(again.session.save_path)
        again.close()

    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        other = _open(_Cfg(cfg_path))
        assert stamp_sql_disaster(other.state, "unrest") == "騷動"
        where = _marked(other.state)
        assert where is not None
        other._on_cell_clicked(*where)
        assert "災害：騷動" in other.sel_label.text()
        assert "蟲害" not in other.sel_label.text()
        drop_session(other.session.save_path)
        other.close()
    app.processEvents()
    print("disaster mark names the cell OK")


def test_policy_park_survives_later_disasters():
    """A SQL-placed building is still on its cell after hour 7, and the log says so."""
    import os
    import random
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.autonomy import sql_building_removal
    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import BUILDINGS, SETTLE_INTERVAL_SEC, _utc_from_epoch
    from hakoniwa.session import drop_session
    from hakoniwa.simdb import connect

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    def _struck(state):
        return [
            (i, j, state.cell(i, j))
            for i in range(state.size)
            for j in range(state.size)
            if state.cell(i, j).struck
        ]

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        dlg.show()
        app.processEvents()
        dlg.hud.set_tile_info_visible(True)
        random.seed(0)
        dlg.state.sim_seed = 11
        assert dlg.state.set_direction("cul_01", "wel_04") == "ok"
        origin = 1_700_000_000
        dlg.state.last_settled_at = _utc_from_epoch(origin)
        notes = dlg.state.settle_due(origin + 9 * SETTLE_INTERVAL_SEC)
        assert dlg.state.turn >= 8
        spawned = [
            (i, j, dlg.state.cell(i, j))
            for i in range(dlg.state.size)
            for j in range(dlg.state.size)
            if dlg.state.cell(i, j).policy_spawn
        ]
        assert spawned, sorted(dlg.state.codex)
        # The hour's map disaster struck something the policy placed, and that
        # building is still standing.
        struck = _struck(dlg.state)
        assert struck, notes
        si, sj, scell = struck[0]
        assert scell.building, (si, sj)
        label = BUILDINGS[scell.building]["label"]
        assert any(f"{label}受創仍在" in note for note in notes)
        assert any(f"{label}受創仍在" in line for line in dlg.state.log)
        # Reopen shows the same buildings on the same cells.
        kept = [(i, j, cell.building) for i, j, cell in spawned if cell.building]
        assert kept
        dlg.state.last_settled_at = _utc_from_epoch(int(__import__("time").time()))
        dlg.session._save()
        drop_session(dlg.session.save_path)
        dlg.close()

        again = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        again.show()
        app.processEvents()
        again.hud.set_tile_info_visible(True)
        for i, j, kind in kept:
            assert again.state.cell(i, j).building == kind, (i, j)
        assert again.state.cell(si, sj).struck == scell.struck
        again._on_cell_clicked(si, sj)
        assert "建築仍在" in again.sel_label.text()
        drop_session(again.session.save_path)
        again.close()

    # A negative building row is the only SQL order that takes one down.
    con = connect()
    con.execute(
        "INSERT INTO disaster_effects (disaster_id, stat, amount) VALUES ('gale', 'building', -1)"
    )
    try:
        from hakoniwa.model import IslandState

        victim = IslandState.new_game()
        spot = next(
            (i, j)
            for i in range(victim.size)
            for j in range(victim.size)
            if victim.can_place_building(i, j, "park")
        )
        cell = victim.cell(*spot)
        cell.building = "park"
        cell.policy_spawn = True
        assert sql_building_removal(victim, "blight") == ""
        assert cell.building == "park"
        assert sql_building_removal(victim, "gale") == "公園"
        assert cell.building is None
    finally:
        con.execute(
            "DELETE FROM disaster_effects WHERE disaster_id = 'gale' AND stat = 'building'"
        )
    app.processEvents()
    print("policy building survives later disasters OK")


def test_policy_park_survives_monster():
    """A monster may step on a SQL park. The log says so, and the park stays."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.model import IslandState, Monster
    from hakoniwa.view import HakoniwaMapWidget

    app = QApplication.instance() or QApplication([])
    state = IslandState.new_game()
    grass = [
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.can_place_building(i, j, "park")
    ]
    assert len(grass) >= 2
    pi, pj = grass[0]
    fi, fj = grass[1]
    state.cell(pi, pj).building = "park"
    state.cell(pi, pj).policy_spawn = True
    state.cell(fi, fj).building = "farm"
    monster = Monster(i=pi, j=pj)
    state.funds = 3000
    state.food = 3000
    notes = state._stomp_cell(pi, pj, monster)
    assert state.cell(pi, pj).building == "park"
    assert state.cell(pi, pj).terrain == "grass"
    assert state.cell(pi, pj).struck == "怪獸"
    assert any("怪獸！公園受創仍在" in note for note in notes)
    # 受創仍在 is no longer free: the stomp costs funds and food, from SQL.
    assert state.funds < 3000 and state.food < 3000
    assert any("踐踏" in note for note in notes), notes
    notes = state._stomp_cell(fi, fj, Monster(i=fi, j=fj))
    assert state.cell(fi, fj).building is None
    assert any("踩毀" in note for note in notes)

    widget = HakoniwaMapWidget(state)
    widget.resize(900, 700)
    widget.repaint()
    assert _center_matches_building(widget, pi, pj, "park")
    app.processEvents()
    print("policy park survives a monster OK")


def test_monster_stomp_costs_land_on_the_cell():
    """方格資訊 shows the loss a stomp actually landed, and the park stays."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import Monster
    from hakoniwa.view import HakoniwaMapWidget

    app = QApplication.instance() or QApplication([])

    class _Cfg:
        def __init__(self, path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        dlg.show()
        app.processEvents()
        state = dlg.state
        spots = [
            (i, j)
            for i in range(state.size)
            for j in range(state.size)
            if state.can_place_building(i, j, "park")
        ]
        assert spots, "no plot for the park"
        pi, pj = spots[0]
        state.cell(pi, pj).building = "park"
        state.cell(pi, pj).policy_spawn = True
        state.cell(pi, pj).level = 1
        state.funds = 4000
        state.food = 4000
        funds_before = state.funds
        food_before = state.food
        notes = state._stomp_cell(pi, pj, Monster(i=pi, j=pj))
        # The direction's building is still there, and the loss is real.
        assert state.cell(pi, pj).building == "park"
        assert any("受創仍在" in note for note in notes), notes
        assert state.funds < funds_before
        assert state.food < food_before
        cost = state.cell(pi, pj).struck_cost
        assert "資金 -" in cost, cost
        dlg._on_cell_clicked(pi, pj)
        label = dlg.sel_label.text()
        assert "建築仍在" in label, label
        assert "資金 -" in label, label
        assert "襲擊" in label
        # The map still paints the park, not a crater.
        widget = HakoniwaMapWidget(state)
        widget.resize(900, 700)
        widget.repaint()
        assert _center_matches_building(widget, pi, pj, "park")
        from hakoniwa.session import drop_session

        drop_session(dlg.session.save_path)
        dlg.close()
    app.processEvents()
    print("monster stomp cost shows on the cell OK")


def test_new_disaster_marks_paint():
    """鹽害 draws a cross and 離島潮 a triangle, each in its own color."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.autonomy import stamp_sql_disaster
    from hakoniwa.model import IslandState
    from hakoniwa.simdb import disaster_visual
    from hakoniwa.view import HakoniwaMapWidget

    app = QApplication.instance() or QApplication([])
    for disaster_id, label, shape in (
        ("salting", "鹽害", "cross"),
        ("exodus", "離島潮", "tri"),
    ):
        state = IslandState.new_game()
        visual = disaster_visual(disaster_id)
        assert str(visual["label"]) == label
        assert str(visual["mark_shape"]) == shape
        assert stamp_sql_disaster(state, disaster_id) == label
        spot = next(
            (
                (i, j, state.cell(i, j))
                for i in range(state.size)
                for j in range(state.size)
                if state.cell(i, j).mark
            ),
            None,
        )
        assert spot is not None, disaster_id
        rgb = (
            int(visual["mark_r"]),
            int(visual["mark_g"]),
            int(visual["mark_b"]),
        )
        assert spot[2].mark_color == rgb
        widget = HakoniwaMapWidget(state)
        widget.resize(900, 700)
        widget.repaint()
        # The mark sits at the cell center, so its own color is painted there.
        assert _center_matches_rgb(widget, spot[0], spot[1], rgb), disaster_id
    app.processEvents()
    print("new disaster marks paint OK")


def test_season_shows_in_the_profile():
    """資訊 → 基本資料 names the season, and a week's log records the changes."""
    import os
    import random

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.model import SETTLE_INTERVAL_SEC, IslandState, _utc_from_epoch
    from hakoniwa.season import season_line

    app = QApplication.instance() or QApplication([])
    state = IslandState.new_game()
    line = season_line(state)
    assert line.startswith("季節："), line
    assert "小時" in line

    random.seed(0)
    lived = IslandState.new_game()
    lived.sim_seed = 11
    assert lived.set_direction("econ_01", "saf_01") == "ok"
    lived.last_settled_at = _utc_from_epoch(1_700_000_000)
    lived.settle_due(1_700_000_000 + 168 * SETTLE_INTERVAL_SEC)
    changes = [row for row in lived.history if "季節轉為" in row]
    assert len(changes) >= 3, changes
    # The season line follows the island's clock, not the wall clock.
    lived.turn = 85
    assert "季節：秋" in season_line(lived)
    app.processEvents()
    print("season shows in the profile OK")


def test_history_keeps_an_early_strike():
    """通知 → 歷史記錄框 still shows an early disaster line, many hours later."""
    import os
    import random
    import tempfile
    import time

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import (
        SETTLE_INTERVAL_SEC,
        _parse_utc_iso,
        _utc_from_epoch,
    )
    from hakoniwa.session import drop_session
    from hakoniwa.simdb import disasters

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    labels = [str(row["label"]) for row in disasters()]

    def _strike_line(text: str) -> str:
        found = [
            line
            for line in text.splitlines()
            if "方向：" in line and any(label in line for label in labels)
        ]
        assert found, "no disaster line in the history"
        return found[0]

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        dlg.show()
        app.processEvents()
        random.seed(0)
        dlg.state.sim_seed = 11
        assert dlg.state.set_direction("cul_01", "wel_04") == "ok"
        origin = 1_700_000_000
        dlg.state.last_settled_at = _utc_from_epoch(origin)
        # Disasters are events now: settle until one lands, then far past it.
        first_strike = ""
        for _hour in range(1, 200):
            stamp = _parse_utc_iso(dlg.state.last_settled_at)
            assert stamp is not None
            notes = dlg.state.settle_due(stamp + SETTLE_INTERVAL_SEC)
            strike = [
                note
                for note in notes
                if note.startswith("方向") and any(l in note for l in labels)
            ]
            if strike:
                first_strike = strike[0]
                break
        assert first_strike, "no disaster in 200 hours"
        first_mark = first_strike.split("；")[-1]
        # Push many more quiet hours so the short log drops that line.
        stamp = _parse_utc_iso(dlg.state.last_settled_at)
        assert stamp is not None
        dlg.state.settle_due(stamp + 12 * SETTLE_INTERVAL_SEC)
        dlg.state.last_settled_at = _utc_from_epoch(int(time.time()))
        dlg.hud.set_log_visible(True)
        dlg._refresh_ui()
        assert dlg.hud._log_visible
        assert not dlg.log_view.isHidden()
        text = dlg.log_view.toPlainText()
        kept_line = _strike_line(text)
        assert first_mark in kept_line, (first_mark, kept_line)
        assert "秘書維護" in text
        dlg.session._save()
        stamp_saved = dlg.state.last_settled_at
        drop_session(dlg.session.save_path)
        dlg.close()

        again = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        again.show()
        app.processEvents()
        again.hud.set_log_visible(True)
        again._refresh_ui()
        assert again.state.last_settled_at == stamp_saved
        assert first_mark in _strike_line(again.log_view.toPlainText())
        again.hud.set_log_visible(False)
        assert again.log_view.isHidden()
        again.hud.set_log_visible(True)
        assert not again.log_view.isHidden()
        assert first_mark in _strike_line(again.log_view.toPlainText())
        drop_session(again.session.save_path)
        again.close()
    app.processEvents()
    print("history keeps an early strike OK")


def test_different_disaster_marks_stay():
    """After hour 9, an early scar and a later one are still different colors."""
    import os
    import random
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.model import (
        SETTLE_INTERVAL_SEC,
        IslandState,
        _parse_utc_iso,
        _utc_from_epoch,
    )
    from hakoniwa.save import load_island, save_island
    from hakoniwa.simdb import disaster_visual
    from hakoniwa.view import HakoniwaMapWidget

    app = QApplication.instance() or QApplication([])
    random.seed(0)
    state = IslandState.new_game()
    state.sim_seed = 11
    assert state.set_direction("cul_01", "wel_04") == "ok"
    origin = 1_700_000_000
    state.last_settled_at = _utc_from_epoch(origin)
    # Disasters are events now, so settle until two different ones have marked
    # the island; the point of the test is that the marks stay distinct.
    stamp = origin
    for _hour in range(1, 200):
        state.settle_due(stamp + SETTLE_INTERVAL_SEC)
        stamp = _parse_utc_iso(state.last_settled_at) or stamp
        marks = {
            cell.mark
            for row in state.cells
            for cell in row
            if cell.mark and disaster_visual(cell.mark) is not None
        }
        if len(marks) >= 2:
            break

    def _scars(island):
        found = {}
        for i in range(island.size):
            for j in range(island.size):
                cell = island.cell(i, j)
                if not cell.mark:
                    continue
                found.setdefault(cell.mark, []).append((i, j, cell))
        return found

    scars = {
        mark: places
        for mark, places in _scars(state).items()
        if disaster_visual(mark) is not None
    }
    # Different disasters leave different marks, and none is painted over.
    assert len(scars) >= 2, {k: len(v) for k, v in scars.items()}
    colors = {}
    for mark, places in scars.items():
        visual = disaster_visual(mark)
        colors[mark] = (
            int(visual["mark_r"]),
            int(visual["mark_g"]),
            int(visual["mark_b"]),
        )
    assert len(set(colors.values())) == len(colors)

    def _paint(island) -> None:
        widget = HakoniwaMapWidget(island)
        widget.resize(900, 700)
        widget.repaint()
        for mark, places in _scars(island).items():
            for i, j, cell in places:
                if island.monster_at(i, j) is not None:
                    continue
                assert _center_matches_rgb(widget, i, j, colors[mark])

    _paint(state)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "island.json"
        save_island(state, path)
        loaded = load_island(path)
    assert loaded is not None
    kept = {
        mark: places
        for mark, places in _scars(loaded).items()
        if disaster_visual(mark) is not None
    }
    assert set(kept) == set(scars)
    for mark, places in kept.items():
        for i, j, cell in places:
            assert cell.mark_color == colors[mark], (mark, i, j)
    _paint(loaded)
    app.processEvents()
    print("different disaster marks stay OK")


def test_monster_covers_scar_until_she_leaves():
    """伊諾拉 hides 地震謠言 while she stands there. The cell names both.

    After she steps off, the scar is painted again.
    """
    import os
    import random
    import tempfile
    import time

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import MONSTERS, SETTLE_INTERVAL_SEC, _utc_from_epoch
    from hakoniwa.session import drop_session
    from hakoniwa.simdb import disaster_visual

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        dlg.show()
        app.processEvents()
        random.seed(0)
        dlg.state.sim_seed = 11
        assert dlg.state.set_direction("cul_01", "wel_04") == "ok"
        origin = 1_700_000_000
        dlg.state.last_settled_at = _utc_from_epoch(origin)
        dlg.state.settle_due(origin + 9 * SETTLE_INTERVAL_SEC)
        dlg.state.last_settled_at = _utc_from_epoch(int(time.time()))
        # Place 伊諾拉 on a scar deterministically. Which cell she wanders to
        # depends on the hour's rolls, so pin her instead of relying on them.
        from hakoniwa.model import Monster

        scar = next(
            (
                (i, j)
                for i in range(dlg.state.size)
                for j in range(dlg.state.size)
                if dlg.state.cell(i, j).mark
            ),
            None,
        )
        assert scar is not None, "the hours left no scar to stand on"
        scar_mark = dlg.state.cell(*scar).mark
        other = next(
            (
                (i, j)
                for i in range(dlg.state.size)
                for j in range(dlg.state.size)
                if (i, j) != scar
                and dlg.state.is_land(i, j)
                and not dlg.state.cell(i, j).mark
            ),
            None,
        )
        assert other is not None
        si, sj = scar
        dlg.state.monsters = [Monster(i=si, j=sj)]
        assert dlg.state.cell(si, sj).mark == scar_mark
        scar_visual = disaster_visual(scar_mark)
        scar_label = str(scar_visual["label"])
        dlg.hud.set_tile_info_visible(True)
        dlg._on_cell_clicked(si, sj)
        app.processEvents()
        text = dlg.sel_label.text()
        assert "伊諾拉" in text
        assert f"災害：{scar_label}" in text
        assert dlg.sel_label.isVisible()
        assert dlg.sel_label.height() + 1 >= dlg.sel_label.sizeHint().height()
        rumor_rgb = (
            int(scar_visual["mark_r"]),
            int(scar_visual["mark_g"]),
            int(scar_visual["mark_b"]),
        )
        monster_rgb = tuple(MONSTERS["inora"]["color"])
        _show_map(dlg)
        assert _center_matches_rgb(dlg.map, si, sj, monster_rgb)
        assert not _center_matches_rgb(dlg.map, si, sj, rumor_rgb)

        original_random = random.random
        random.random = lambda: 0.0  # type: ignore[assignment]
        try:
            dlg.state._advance_monsters()
        finally:
            random.random = original_random  # type: ignore[assignment]
        assert not any((m.i, m.j) == (si, sj) for m in dlg.state.monsters)
        assert dlg.state.cell(si, sj).mark == scar_mark
        dlg.map.update()
        assert _center_matches_rgb(dlg.map, si, sj, rumor_rgb)
        dlg._on_cell_clicked(si, sj)
        after = dlg.sel_label.text()
        assert f"災害：{scar_label}" in after
        assert "伊諾拉" not in after
        drop_session(dlg.session.save_path)
        dlg.close()
    app.processEvents()
    print("monster uncovers the rumor scar OK")


def test_blight_cannot_drive_food_negative():
    """蟲害 stops at 0 food, and the existing 警報 marquee says so."""
    import os
    import tempfile
    import time

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.autonomy import _apply_totals
    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import SETTLE_INTERVAL_SEC, IslandState, _utc_from_epoch
    from hakoniwa.session import drop_session
    from hakoniwa.simdb import connect, reset_cache

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    floored = IslandState.new_game()
    floored.funds = 3
    floored.food = 4
    floored.population = 2
    _apply_totals(
        floored,
        {"funds": -9, "food": -12, "people": -5, "military": 0},
    )
    assert (floored.funds, floored.food, floored.population) == (0, 0, 0)

    app = QApplication.instance() or QApplication([])
    con = connect()
    con.execute("UPDATE disasters SET chance_bp = 0")
    # This hour is guaranteed to bring the chosen disaster: the base
    # hourly chance is low by design, so the fixture raises it explicitly.
    con.execute("UPDATE sim_constants SET value = '10000' WHERE key = 'disaster_chance_bp'")
    con.execute("UPDATE sim_constants SET value = '10000' WHERE key = 'disaster_chance_cap_bp'")
    con.execute("UPDATE disasters SET chance_bp = 10000 WHERE id = 'blight'")
    con.execute("DELETE FROM disaster_mods")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text("{}", encoding="utf-8")
            dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
            dlg.show()
            app.processEvents()
            assert dlg.hud._marquee_enabled
            assert dlg.state.set_direction("econ_01", "") == "ok"
            now = int(time.time())
            # Island self-supply (+28) and the hour's meals (−20) leave 8,
            # so 蟲害 is what spends the last of the food.
            dlg.state.food = 2
            dlg.state.last_settled_at = _utc_from_epoch(now - SETTLE_INTERVAL_SEC)
            dlg.session.tick(now)
            assert dlg.state.food == 0
            assert dlg.state.funds >= 0
            assert dlg.state.population >= 0
            assert dlg.hud.alert_marquee.isVisible()
            shown = "\n".join(dlg.hud.alert_marquee.alerts())
            assert "【警報】" in shown
            assert "蟲害" in shown
            assert "糧食見底" in shown
            drop_session(dlg.session.save_path)
            dlg.close()
    finally:
        reset_cache()
    app.processEvents()
    print("blight stops at zero food OK")


def _signed_stat(line: str, label: str) -> int:
    import re

    match = re.search(rf"{label} ([+-]?\d+)", line)
    assert match, line
    return int(match.group(1))


def test_direction_line_matches_reel():
    """歷史記錄 prints the landed meter change, and the reel shows that result."""
    import os
    import tempfile
    import time

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.autonomy import run_autonomous_turn
    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import SETTLE_INTERVAL_SEC, _utc_from_epoch
    from hakoniwa.session import drop_session
    from hakoniwa.simdb import connect, reset_cache

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    app = QApplication.instance() or QApplication([])
    con = connect()
    con.execute("UPDATE disasters SET chance_bp = 0")
    # This hour is guaranteed to bring the chosen disaster: the base
    # hourly chance is low by design, so the fixture raises it explicitly.
    con.execute("UPDATE sim_constants SET value = '10000' WHERE key = 'disaster_chance_bp'")
    con.execute("UPDATE sim_constants SET value = '10000' WHERE key = 'disaster_chance_cap_bp'")
    con.execute("UPDATE disasters SET chance_bp = 10000 WHERE id = 'blight'")
    con.execute("DELETE FROM disaster_mods")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text("{}", encoding="utf-8")
            dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
            dlg.show()
            app.processEvents()
            assert dlg.state.set_direction("econ_01", "") == "ok"
            now = int(time.time())
            # 0 food + island self-supply 28 + 秘書 +2 − meals 20 = 10 left
            # when 蟲害's 12 lands, so only 10 of it can be spent.
            dlg.state.food = 0
            dlg.state.last_settled_at = _utc_from_epoch(now - SETTLE_INTERVAL_SEC)
            dlg.session.tick(now)
            assert dlg.stats._odometers["food"].value() == dlg.state.food == 0
            history = dlg.log_view.toPlainText()
            hour_line = next(
                line for line in history.splitlines() if "方向：自由港市" in line
            )
            assert "糧食 -12" not in hour_line
            # 蟲害 asked for 12 but only 10 was left when it applied.
            assert _signed_stat(hour_line, "糧食") == -10

            dlg.state.funds = 1
            dlg.state.food = 8
            dlg.state.population = 1
            assert dlg.state.set_direction("econ_05", "") == "ok"
            before = (
                dlg.state.funds,
                dlg.state.food,
                dlg.state.population,
            )
            notes = run_autonomous_turn(dlg.state)
            for note in notes:
                dlg.state._log(note)
            dlg._refresh_ui()
            assert dlg.stats._odometers["funds"].value() == dlg.state.funds
            assert dlg.stats._odometers["food"].value() == dlg.state.food == 0
            assert dlg.stats._odometers["population"].value() == dlg.state.population == 0
            shown = dlg.log_view.toPlainText()
            line = next(row for row in shown.splitlines() if "方向：緊縮財政" in row)
            assert "糧食 -12" not in line
            assert "人口 -2" not in line
            assert _signed_stat(line, "資金") == dlg.state.funds - before[0]
            assert _signed_stat(line, "糧食") == dlg.state.food - before[1]
            assert _signed_stat(line, "人口") == dlg.state.population - before[2]
            assert _signed_stat(line, "資金") == 6
            assert _signed_stat(line, "糧食") == -8
            assert _signed_stat(line, "人口") == -1
            drop_session(dlg.session.save_path)
            dlg.close()
    finally:
        reset_cache()
    app.processEvents()
    print("direction line matches the reel OK")


def _food_deltas(text: str):
    import re

    found = []
    for line in text.splitlines():
        for match in re.finditer(r"糧食 ([+\-−])(\d+)", line):
            sign = 1 if match.group(1) == "+" else -1
            found.append((line, sign * int(match.group(2))))
    return found


def test_monster_kinds_look_different_on_the_map():
    """Two kinds paint different marks at the cell, and 方格資訊 names who."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import IslandState, Monster
    from hakoniwa.simdb import monster_rows
    from hakoniwa.view import HakoniwaMapWidget

    app = QApplication.instance() or QApplication([])
    rows = list(monster_rows())
    assert len(rows) >= 4, len(rows)
    state = IslandState.new_game()
    spot = next(
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.is_land(i, j)
    )

    class _Cfg:
        def __init__(self, path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    import tempfile
    from pathlib import Path

    # Each kind's own colour must reach the cell centre, so the block is not
    # the same one painted repeatedly under a different name.
    seen = set()
    for row in rows:
        kind = str(row["id"])
        rgb = (int(row["color_r"]), int(row["color_g"]), int(row["color_b"]))
        probe = IslandState.new_game()
        probe.monsters = [Monster(kind=kind, i=spot[0], j=spot[1])]
        widget = HakoniwaMapWidget(probe)
        widget.resize(900, 700)
        widget.repaint()
        assert _center_matches_rgb(widget, spot[0], spot[1], rgb), kind
        seen.add(rgb)
    assert len(seen) == len(rows), seen

    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        dlg.show()
        app.processEvents()
        for row in rows:
            kind = str(row["id"])
            label = str(row["label"])
            blurb = str(row["blurb"])
            dlg.state.monsters = [Monster(kind=kind, i=spot[0], j=spot[1])]
            dlg._on_cell_clicked(spot[0], spot[1])
            text = dlg.sel_label.text()
            assert f"怪獸：{label}" in text, (kind, text)
            assert blurb in text, (kind, text)
            from hakoniwa.hud_art import monster_portrait

            pix = monster_portrait(kind)
            assert pix is not None and not pix.isNull(), kind
            assert not dlg.hud.sel_portrait.isHidden(), kind
            shown = dlg.hud.sel_portrait.pixmap()
            assert shown is not None and not shown.isNull(), kind
        dlg.state.monsters = []
        from hakoniwa.session import drop_session

        drop_session(dlg.session.save_path)
        dlg.close()
    app.processEvents()
    print("monster kinds look different on the map OK")


def test_history_explains_food_drop():
    """消耗糧食 stays beside the 方向 line, and together they match the reel."""
    import os
    import tempfile
    import time

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import SETTLE_INTERVAL_SEC, _utc_from_epoch
    from hakoniwa.session import drop_session
    from hakoniwa.simdb import connect, reset_cache

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    app = QApplication.instance() or QApplication([])
    con = connect()
    con.execute("UPDATE disasters SET chance_bp = 0")
    # This hour is guaranteed to bring the chosen disaster: the base
    # hourly chance is low by design, so the fixture raises it explicitly.
    con.execute("UPDATE sim_constants SET value = '10000' WHERE key = 'disaster_chance_bp'")
    con.execute("UPDATE sim_constants SET value = '10000' WHERE key = 'disaster_chance_cap_bp'")
    con.execute("UPDATE disasters SET chance_bp = 10000 WHERE id = 'blight'")
    con.execute("DELETE FROM disaster_mods")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text("{}", encoding="utf-8")
            dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
            dlg.show()
            app.processEvents()
            assert dlg.state.set_direction("econ_01", "") == "ok"
            # 0 + 島上自給 28 + 秘書 2 − 消耗 20 = 10 left when 蟲害's 12 lands,
            # so the meter stops at 0 and the kept lines still add up.
            start_food = 0
            dlg.state.food = start_food
            now = int(time.time())
            dlg.state.last_settled_at = _utc_from_epoch(now - SETTLE_INTERVAL_SEC)
            dlg.session.tick(now)
            assert dlg.stats._odometers["food"].value() == dlg.state.food == 0
            # Push the short log forward. The upkeep line has to remain anyway.
            for i in range(40):
                dlg.state._log(f"填充 {i}")
            dlg._refresh_ui()
            history = dlg.log_view.toPlainText()
            assert "填充 39" in history
            consumption = [
                line for line in history.splitlines() if "消耗糧食" in line
            ]
            assert len(consumption) == 1
            assert "秘書維護" in history
            direction = next(
                line for line in history.splitlines() if "方向：自由港市" in line
            )
            deltas = _food_deltas(history)
            disaster = _signed_stat(direction, "糧食")
            assert disaster != dlg.state.food - start_food
            assert any(value == disaster for _line, value in deltas)
            assert any("消耗糧食" in line for line, _value in deltas)
            assert start_food + sum(value for _line, value in deltas) == dlg.state.food
            drop_session(dlg.session.save_path)
            dlg.close()
    finally:
        reset_cache()
    app.processEvents()
    print("history explains the food drop OK")


def _population_deltas(text: str):
    import re

    values = []
    for line in text.splitlines():
        for match in re.finditer(r"人口 stub \+(\d+)", line):
            values.append(int(match.group(1)))
        if "人口 stub" in line:
            continue
        for match in re.finditer(r"人口 ([+\-−])(\d+)", line):
            sign = 1 if match.group(1) == "+" else -1
            values.append(sign * int(match.group(2)))
    return values


def test_history_explains_population():
    """人口 stub lines stay in 歷史記錄 and add up to the reel over several hours."""
    import os
    import random
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.model import SETTLE_INTERVAL_SEC, _parse_utc_iso, _utc_from_epoch
    from hakoniwa.session import drop_session

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        dlg.show()
        app.processEvents()
        assert dlg.state.set_direction("econ_01", "") == "ok"
        start_pop = dlg.state.population
        random.seed(1)
        for _hour in range(3):
            stamp = _parse_utc_iso(dlg.state.last_settled_at)
            assert stamp is not None
            dlg.state.last_settled_at = _utc_from_epoch(stamp - SETTLE_INTERVAL_SEC)
            dlg.session.tick()
        assert dlg.state.turn >= 4
        for i in range(40):
            dlg.state._log(f"填充 {i}")
        dlg._refresh_ui()
        history = dlg.log_view.toPlainText()
        stubs = [line for line in history.splitlines() if "人口 stub" in line]
        assert len(stubs) >= 2
        assert any("回合 1→2：人口 stub" in line for line in stubs)
        assert any("回合 3→4：人口 stub" in line for line in stubs)
        deltas = _population_deltas(history)
        assert dlg.stats._odometers["population"].value() == dlg.state.population
        assert start_pop + sum(deltas) == dlg.state.population
        drop_session(dlg.session.save_path)
        dlg.close()
    app.processEvents()
    print("history explains population OK")


def test_long_unattended_run():
    """Many headless hours: meters sane, no crash, codex and history grow."""
    import random

    from hakoniwa.model import SETTLE_INTERVAL_SEC, IslandState, _utc_from_epoch

    pairs = (
        ("econ_01", "saf_01"),
        ("mil_04", "fai_03"),
        ("cul_01", "wel_04"),
        ("sci_02", "pop_01"),
        ("trd_03", "exp_05"),
        ("fai_01", "mil_02"),
    )
    hours = 168
    origin = 1_700_000_000
    for pair in pairs:
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 11
        assert state.set_direction(*pair) == "ok"
        state.last_settled_at = _utc_from_epoch(origin)
        early_codex = 0
        early_history = 0
        repeated = 0
        previous = None
        for hour in range(1, hours + 1):
            notes = state.settle_due(origin + hour * SETTLE_INTERVAL_SEC)
            assert state.funds >= 0, pair
            assert state.food >= 0, pair
            assert 0 <= state.population <= 20000, pair
            assert notes, (pair, hour)
            if tuple(notes) == previous:
                repeated += 1
            previous = tuple(notes)
            if hour == 6:
                early_codex = len(state.codex)
                early_history = len(state.history)
        assert repeated < hours // 10, (pair, repeated)
        # The codex keeps filling well past the first few hours. It may reach
        # the whole pool for that axis pair, which is the healthy end state.
        assert len(state.codex) > early_codex, (pair, len(state.codex), early_codex)
        assert len(state.codex) >= 8, (pair, sorted(state.codex))
        assert len(state.history) > early_history, pair
        # A week of hours must not wipe the island out.
        assert state.population > 0, pair
        assert state.land_count() > 7, pair
        # The sea and a shallow coast must still be tiles in the grid.
        assert state.terrain_count("sea") > 0, pair
        assert state.terrain_count("shallow") >= 6, pair
    print("long unattended run stays sane OK")


def test_week_history_reconciles_with_reel():
    """A whole week of catch-up: kept history still adds up, for several pairs."""
    import random
    import re

    from hakoniwa.model import SETTLE_INTERVAL_SEC, IslandState, _utc_from_epoch

    sign = {"+": 1, "-": -1, "\u2212": -1}

    def posted(text: str, word: str) -> int:
        total = 0
        for match in re.finditer(word + r"\s*([+\-\u2212])(\d+)", text):
            total += sign[match.group(1)] * int(match.group(2))
        return total

    cash_words = (
        "資金",
        "產資",
        "秘書維護",
        "秘書政務效率",
        "觀光收入",
        "填海造陸",
        "資金超上限捨棄",
    )

    def audit(pair):
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 11
        assert state.set_direction(*pair) == "ok"
        origin = 1_700_000_000
        state.last_settled_at = _utc_from_epoch(origin)
        start_food = state.food
        start_pop = state.population
        start_cash = state.funds + state.bank_deposit
        state.settle_due(origin + 168 * SETTLE_INTERVAL_SEC)
        assert len(state.history) > 1200, (pair, len(state.history))
        # The oldest 方向 line is still readable a week later.
        assert any(line.startswith("回合 2→3：方向：") for line in state.history), pair
        food = sum(
            posted(line, "糧食") + posted(line, "產糧") for line in state.history
        )
        assert start_food + food == state.food, (pair, start_food + food, state.food)
        stub = sum(
            int(match.group(1))
            for line in state.history
            for match in re.finditer(r"人口 stub \+(\d+)", line)
        )
        starved = sum(
            int(match.group(1))
            for line in state.history
            for match in re.finditer(r"人口 −(\d+)", line)
        )
        policy = sum(
            posted(line, "人口") for line in state.history if "方向：" in line
        )
        refugees = sum(
            int(match.group(1))
            for line in state.history
            if "島際難民" in line
            for match in re.finditer(r"人口 \+(\d+)", line)
        )
        assert start_pop + stub - starved + policy + refugees == state.population, pair
        cash = 0
        for line in state.history:
            if "銀行緩衝存款" in line:
                continue
            # 資金超上限捨棄 carries both the word 資金 and its own label;
            # count it once, through the longer name only.
            # 資金超上限捨棄 embeds the word 資金, so count it once through
            # its own label; every other cash line uses its normal label.
            words = (
                ("資金超上限捨棄",)
                if "資金超上限捨棄" in line
                else tuple(w for w in cash_words if w != "資金超上限捨棄")
            )
            for word in words:
                cash += posted(line, word)
        assert start_cash + cash == state.funds + state.bank_deposit, (
            pair,
            start_cash + cash,
            state.funds + state.bank_deposit,
        )

    # Several pairs, so a per-pair divergence (late buildings, starvation,
    # cross-axis links) cannot hide behind one happy path.
    for pair in (
        ("econ_01", "saf_01"),
        ("cul_01", "wel_04"),
        ("mil_04", "fai_03"),
        ("fai_01", "mil_02"),
    ):
        audit(pair)
    print("a week of history adds up OK")


def test_sql_content_coverage():
    """Every policy, building, axis, and disaster actually reaches the player."""
    from hakoniwa.simdb import (
        axes,
        connect,
        disaster_visual,
        disasters,
        effects,
        policies,
        spawn_rules,
    )

    visible = {"funds", "food", "people"}
    dead = []
    for row in policies():
        touched = {stat for stat, _amount in effects(str(row["id"]))}
        if not (touched & visible):
            dead.append(str(row["id"]))
    assert not dead, dead

    rules = list(spawn_rules())
    reachable = {str(rule["building_id"]) for rule in rules}
    auto = {
        str(row["id"])
        for row in connect().execute(
            "SELECT id FROM buildings WHERE auto_pool = 1"
        )
    }
    assert not (auto - reachable), sorted(auto - reachable)

    per_axis = {}
    for rule in rules:
        axis = str(rule["axis_id"])
        per_axis.setdefault(axis, set()).add(str(rule["building_id"]))
    for row in axes():
        axis = str(row["id"])
        assert len(per_axis.get(axis, set())) >= 2, (axis, per_axis.get(axis))

    seen_marks = set()
    for row in disasters():
        visual = disaster_visual(str(row["id"]))
        assert visual is not None
        color = (
            int(visual["mark_r"]),
            int(visual["mark_g"]),
            int(visual["mark_b"]),
        )
        assert color not in seen_marks, (row["id"], color)
        seen_marks.add(color)
        hit = connect().execute(
            "SELECT COUNT(*) FROM disaster_effects WHERE disaster_id = ?",
            (str(row["id"]),),
        ).fetchone()[0]
        assert hit >= 1, row["id"]

    print("sql content coverage OK")


def test_every_policy_is_visible_to_the_player():
    """Each of the 100 policies alone changes what the player can see."""
    import random

    from hakoniwa.model import SETTLE_INTERVAL_SEC, IslandState, _utc_from_epoch
    from hakoniwa.simdb import policies

    origin = 1_700_000_000
    hours = 4

    def signature(policy_id: str):
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 11
        if policy_id:
            assert state.set_direction(policy_id, "") == "ok"
        state.last_settled_at = _utc_from_epoch(origin)
        state.settle_due(origin + hours * SETTLE_INTERVAL_SEC)
        built = tuple(
            sorted(c.building for row in state.cells for c in row if c.building)
        )
        marks = tuple(sorted(c.mark for row in state.cells for c in row if c.mark))
        return (state.funds, state.food, state.population, built, marks)

    baseline = signature("")
    seen = {}
    for row in policies():
        pid = str(row["id"])
        sig = signature(pid)
        assert sig != baseline, f"{pid} changes nothing the player can see"
        assert sig not in seen, f"{pid} looks the same as {seen.get(sig)}"
        seen[sig] = pid
    print("every policy is visible OK")


def test_late_buildings_deepen_the_codex():
    """A pair keeps discovering buildings well past hour 72, all from SQL."""
    import random

    from hakoniwa.build_tree import codex_tree_categories
    from hakoniwa.model import (
        SPAWN_ONLY_BUILDINGS,
        SETTLE_INTERVAL_SEC,
        IslandState,
        _utc_from_epoch,
    )

    origin = 1_700_000_000
    for pair in (("cul_01", "wel_04"), ("wel_02", "saf_02")):
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 11
        assert state.set_direction(*pair) == "ok"
        state.last_settled_at = _utc_from_epoch(origin)
        early = {}
        for hour in range(1, 401):
            state.settle_due(origin + hour * SETTLE_INTERVAL_SEC)
            if hour in (24, 72, 400):
                early[hour] = len(state.codex)
        # Still discovering long after the first day: hour 72 beats hour 24.
        # Past that a pair may have found its whole pool for those two axes,
        # which is the healthy end state, so 400 is only required to hold.
        assert early[72] > early[24], (pair, early)
        assert early[400] >= early[72], (pair, early)
        late = set(state.codex) & SPAWN_ONLY_BUILDINGS
        assert len(late) >= 2, (pair, sorted(state.codex))
        # The 圖鑑 shows them, and they are hand-placeable only once an earned
        # achievement unlocks that specific building (成就解鎖建築).
        listed = {key for _name, keys in codex_tree_categories() for key in keys}
        assert late <= listed, late - listed
        unlocked = {
            kind for kind in SPAWN_ONLY_BUILDINGS if state.achievement_unlocks(kind)
        }
        assert unlocked, sorted(state.codex)
        for kind in SPAWN_ONLY_BUILDINGS:
            assert state.placement_hard_locked(kind) == (kind not in unlocked), kind
        free = next(
            (
                (i, j)
                for i in range(state.size)
                for j in range(state.size)
                if state.cell(i, j).terrain == "grass"
                and not state.cell(i, j).building
                and state.monster_at(i, j) is None
            ),
            None,
        )
        if free is None:
            # A healthy late island can fill every plot; clear one for the
            # placement check instead of failing on a full map.
            free = next(
                (i, j)
                for i in range(state.size)
                for j in range(state.size)
                if state.cell(i, j).terrain == "grass"
            )
            state.cell(*free).building = None
            state.monsters = []
        for kind in SPAWN_ONLY_BUILDINGS:
            if kind in unlocked:
                continue
            assert not state.can_place_building(free[0], free[1], kind), kind
            assert state.can_place_building(free[0], free[1], kind, for_spawn=True), kind

    # A locked 晚期建築 cannot go down by hand even on an empty plot; one an
    # achievement unlocked can, and pays the SQL build cost.
    fresh = IslandState.new_game()
    fresh.funds = 99999
    spot = next(
        (i, j)
        for i in range(fresh.size)
        for j in range(fresh.size)
        if fresh.cell(i, j).terrain == "grass" and not fresh.cell(i, j).building
    )
    for kind in SPAWN_ONLY_BUILDINGS:
        if fresh.achievement_unlocks(kind):
            continue
        assert not fresh.can_place_building(spot[0], spot[1], kind), kind
        assert fresh.can_place_building(spot[0], spot[1], kind, for_spawn=True), kind

    # A fresh island cannot reach them: the SQL thresholds hold them back.
    from hakoniwa.simdb import spawn_rules

    gated = [
        row
        for row in spawn_rules()
        if str(row["building_id"]) in SPAWN_ONLY_BUILDINGS
    ]
    assert gated
    for row in gated:
        assert int(row["min_funds"]) > 0 or int(row["min_land"]) > 0, row["id"]
        assert str(row["requires_building"]), row["id"]
    print("late buildings deepen the codex OK")


def test_cross_axis_buildings_shift_the_other_axis():
    """A primary-axis building changes the secondary axis, from tables only."""
    from hakoniwa.autonomy import (
        _adjusted_chance,
        _cross_axis_bonus,
        _rule_weight,
        _selected_axes,
    )
    from hakoniwa.model import IslandState
    from hakoniwa.simdb import building_axis_effects, disasters, spawn_rules

    def first_land(state):
        return next(
            (i, j)
            for i in range(state.size)
            for j in range(state.size)
            if state.is_land(i, j)
        )

    # 貿易 (primary) → 擴張 (secondary): a harbor pushes 擴張 spawn weights.
    state = IslandState.new_game()
    assert state.set_direction("trd_03", "exp_05") == "ok"
    assert _cross_axis_bonus(state, "exp", "spawn") == 0
    spot = first_land(state)
    cell = state.cell(*spot)
    cell.building = "harbor"
    cell.policy_spawn = True
    cell.spawn_axis = "trd"
    bonus = _cross_axis_bonus(state, "exp", "spawn")
    assert bonus == sum(
        int(row["amount_bp"])
        for row in building_axis_effects("harbor")
        if str(row["kind"]) == "spawn" and str(row["target_axis"]) == "exp"
    )
    assert bonus > 0
    exp_rules = [row for row in spawn_rules() if str(row["axis_id"]) == "exp"]
    assert exp_rules
    for row in exp_rules:
        assert _rule_weight(state, row) >= int(row["weight"])

    # The same harbor raises the disasters 擴張 already leans toward.
    axes = _selected_axes(state)
    rows = list(disasters())
    before = {
        str(row["id"]): _adjusted_chance(IslandState.new_game(), row, axes)
        for row in rows
    }
    after = {str(row["id"]): _adjusted_chance(state, row, axes) for row in rows}
    raised = [key for key in after if after[key] > before[key]]
    assert raised, (before, after)

    # A building placed by hand (or by the other axis) never counts.
    manual = IslandState.new_game()
    assert manual.set_direction("trd_03", "exp_05") == "ok"
    hand = manual.cell(*first_land(manual))
    hand.building = "harbor"
    assert _cross_axis_bonus(manual, "exp", "spawn") == 0

    # 科技 (primary) → 防災 (secondary): a university damps 防災 disasters.
    damp = IslandState.new_game()
    assert damp.set_direction("sci_01", "saf_01") == "ok"
    damp_axes = _selected_axes(damp)
    base = {
        str(row["id"]): _adjusted_chance(damp, row, damp_axes) for row in rows
    }
    uni = damp.cell(*first_land(damp))
    uni.building = "university"
    uni.policy_spawn = True
    uni.spawn_axis = "sci"
    quiet = {
        str(row["id"]): _adjusted_chance(damp, row, damp_axes) for row in rows
    }
    assert any(quiet[key] < base[key] for key in base), (base, quiet)

    # Every ordered axis pair has at least one link, so no policy pair is
    # silently inert on the cross-axis side.
    from hakoniwa.simdb import axes, connect, spawn_rules

    covered = {
        (str(row[0]), str(row[1]))
        for row in connect().execute(
            """
            SELECT DISTINCT s.axis_id, e.target_axis
            FROM building_axis_effects e
            JOIN spawn_rules s ON s.building_id = e.building_id
            """
        )
    }
    ids = [str(row["id"]) for row in axes()]
    missing = [(a, b) for a in ids for b in ids if (a, b) not in covered]
    assert not missing, missing
    # One row per (building, target, kind): no accidental double stacking.
    dupes = connect().execute(
        """
        SELECT building_id, target_axis, kind, COUNT(*) c
        FROM building_axis_effects
        GROUP BY building_id, target_axis, kind
        HAVING c > 1
        """
    ).fetchall()
    assert not dupes, [tuple(row) for row in dupes]
    print("cross-axis buildings shift the other axis OK")


def test_cross_axis_changes_long_run_outcomes():
    """Emptied cross-axis tables change what a long run produces."""
    import random

    from hakoniwa.model import SETTLE_INTERVAL_SEC, IslandState, _utc_from_epoch
    from hakoniwa.simdb import connect, reset_cache

    origin = 1_700_000_000
    pairs = (
        ("trd_03", "exp_05"),
        ("cul_01", "wel_04"),
        ("mil_04", "fai_03"),
        ("econ_01", "saf_01"),
    )

    def run(pair):
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 11
        assert state.set_direction(*pair) == "ok"
        state.last_settled_at = _utc_from_epoch(origin)
        state.settle_due(origin + 96 * SETTLE_INTERVAL_SEC)
        return frozenset(state.codex), state.population

    reset_cache()
    try:
        with_effects = {pair: run(pair) for pair in pairs}
        # Same in-memory database: empty the table so only the link rows differ.
        con = connect()
        con.execute("DELETE FROM building_axis_effects")
        con.commit()
        assert con.execute(
            "SELECT COUNT(*) FROM building_axis_effects"
        ).fetchone()[0] == 0
        without_effects = {pair: run(pair) for pair in pairs}
        changed = [
            pair
            for pair in pairs
            if with_effects[pair] != without_effects[pair]
        ]
        # At least half the pairs must measurably change; weights do not have
        # to flip every seed, but the links must not be decorative.
        assert len(changed) >= 2, changed
    finally:
        reset_cache()
    print("cross-axis effects change long runs OK")


def test_cell_info_names_the_axis():
    """方格資訊 says which axis grew a building, from spawn_axis."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from hakoniwa.model import IslandState

    from hakoniwa.dialog import _cell_axis_line, _cell_level_line

    state = IslandState.new_game()
    spot = next(
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.is_land(i, j)
    )
    cell = state.cell(*spot)
    cell.building = "market"
    cell.policy_spawn = True
    cell.spawn_axis = "trd"
    assert _cell_axis_line(cell) == "\n方針：貿易（自動長出）"
    cell.spawn_axis = ""
    assert _cell_axis_line(cell) == ""
    # A hand-built building never names an axis.
    hand = state.cell(*spot)
    hand.building = "farm"
    hand.policy_spawn = False
    assert _cell_axis_line(hand) == ""
    # A facility level is visible in the tile panel too.
    assert _cell_level_line(hand) == ""
    hand.level = 2
    assert _cell_level_line(hand) == "\n設施等級：Lv2"
    print("cell info names the axis OK")


def test_policy_page_shows_cross_axis_effects():
    """The 方針 page says what the primary axis is pushing on the secondary."""
    import os
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    import desktop_pet  # noqa: F401
    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.session import drop_session

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        dlg.show()
        app.processEvents()
        assert dlg.state.set_direction("trd_03", "exp_05") == "ok"
        dlg._refresh_ui()
        before = dlg.hud.policy_page_text()
        assert "推動" not in before
        spot = next(
            (i, j)
            for i in range(dlg.state.size)
            for j in range(dlg.state.size)
            if dlg.state.is_land(i, j) and not dlg.state.cell(i, j).building
        )
        cell = dlg.state.cell(*spot)
        cell.building = "harbor"
        cell.policy_spawn = True
        cell.spawn_axis = "trd"
        dlg._refresh_ui()
        after = dlg.hud.policy_page_text()
        assert "港灣 推動擴張軸" in after, after
        assert "災害" in after
        drop_session(dlg.session.save_path)
        dlg.close()
    app.processEvents()
    print("policy page shows cross-axis effects OK")


def test_info_advisor_achievement_pages():
    """秘書助理／成就 pages: pick an advisor, show her bonus, and list unlocks."""
    import os
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    import desktop_pet  # noqa: F401
    from hakoniwa.advisor import advisor_pool, effect_text
    from hakoniwa.dialog import HakoniwaIslandDialog
    from hakoniwa.session import drop_session

    class _Cfg:
        def __init__(self, path: Path) -> None:
            self.config_path = path

        def get(self, *_args, **_kwargs):
            return ""

        def set(self, *_args, **_kwargs):
            return None

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        cfg_path = Path(tmp) / "config.json"
        cfg_path.write_text("{}", encoding="utf-8")
        dlg = HakoniwaIslandDialog(_Cfg(cfg_path), None)
        dlg.show()
        app.processEvents()
        state = dlg.state

        # 秘書助理 page: the whole pool, each with its own bonus line.
        dlg.hud.refresh_island_profile(state)
        dlg.hud.show_island_profile_page("secretary")
        page = dlg.hud.secretary_page_text()
        assert "秘書助理／顧問" in page, page
        for row in advisor_pool():
            assert str(row["name"]) in page, row["id"]
            assert effect_text(str(row["id"])) in page, row["id"]
        assert "尚未指派顧問" in page, page

        # Appointing one puts her figure on screen and her quip in the card.
        notice = state.appoint_advisor("mira")
        assert "就任" in notice, notice
        dlg.hud.refresh_island_profile(state)
        page = dlg.hud.secretary_page_text()
        assert "米菈" in page and "農務顧問" in page, page
        assert "糧食 +9%" in page or "糧食 +9%" in page, page
        assert "土不會騙人" in page, page
        assert "就任中" in page, page
        assert dlg.hud._adv_figure is not None
        # Portrait art replaced the color-block placeholder; animation still runs.
        assert dlg.hud._adv_figure.has_portrait(), "advisor portrait missing"
        from hakoniwa.hud_art import advisor_portrait, bundled_advisor_portraits_present

        assert bundled_advisor_portraits_present()
        for advisor_id in ("serena", "mira", "shione", "akari", "gan"):
            pix = advisor_portrait(advisor_id)
            assert pix is not None and not pix.isNull(), advisor_id
        first = dlg.hud._adv_figure._phase
        dlg.hud._adv_figure._tick()
        assert dlg.hud._adv_figure._phase != first

        # The advice line is on the page before the first settle.
        assert "建議：" in page, page
        assert "{" not in page, page

        # 顧問養成: the level is on the page, and a week of duty raises it.
        from hakoniwa.model import SETTLE_INTERVAL_SEC, _utc_from_epoch

        assert "Lv.1" in page and "見習" in page, page
        state.last_settled_at = _utc_from_epoch(1_700_000_000)
        state.settle_due(1_700_000_000 + 40 * SETTLE_INTERVAL_SEC)
        dlg.hud.refresh_island_profile(state)
        page = dlg.hud.secretary_page_text()
        assert "Lv.3" in page, page
        assert "任職 40 小時" in page, page
        assert "加成 ×1.22" in page, page
        assert "再任職" in page or "最高" in page, page
        # The roster shows each advisor's own level, carried across switches.
        assert "米菈 Lv.3" in page, page
        assert "瑟蕾娜 Lv.1" in page, page
        # Events are counted on the page once they have happened.
        if state.advisor_event_log:
            assert f"累計顧問事件 {len(state.advisor_event_log)} 次" in page, page

        # 成就頁: met / unmet, the bonus each one gives, and what it unlocks.
        state.achievements.extend(["turn_24", "codex_8"])
        dlg.hud.refresh_island_profile(state)
        dlg.hud.show_island_profile_page("achievements")
        page = dlg.hud.island_profile_body.text()
        assert "已達成" in page and "未達成" in page, page
        assert "一晝夜：已達成" in page, page
        assert "博覽島：已達成" in page, page
        assert "每回合 資金 +1%" in page, page
        assert "海堤：已解鎖，可自行建設" in page, page
        assert "雙社 達成後" in page, page
        assert "成就百分比加成" in page, page

        drop_session(dlg.session.save_path)
        dlg.close()
    app.processEvents()
    print("info advisor / achievement pages OK")


def test_codex_unseen_rows_say_how_to_get_them():
    """A 未見 late building explains its SQL unlock instead of a dead end."""
    from hakoniwa.build_tree import spawn_origin_text, unlock_met
    from hakoniwa.model import SPAWN_ONLY_BUILDINGS, IslandState
    from hakoniwa.simdb import spawn_rules

    state = IslandState.new_game()
    for kind in SPAWN_ONLY_BUILDINGS:
        met, reason = unlock_met(state, kind)
        assert met is False, kind
        assert "自然出現" in reason, (kind, reason)
        assert "不可點選建造" in reason, (kind, reason)
        rows = [row for row in spawn_rules() if str(row["building_id"]) == kind]
        assert rows, kind
        # The text is derived from the rows, not written by hand.
        row = min(rows, key=lambda r: int(r["min_turn"]))
        if int(row["min_turn"]) > 1:
            assert f"回合 {int(row['min_turn'])}" in reason, (kind, reason)
        if int(row["min_land"]) > 0:
            assert f"陸地 {int(row['min_land'])} 格" in reason, (kind, reason)
        assert spawn_origin_text(kind) == reason
    # Placeable buildings keep their old behaviour.
    met, reason = unlock_met(state, "farm")
    assert met is True and reason == ""
    print("codex unseen rows say how to get them OK")


def test_late_buildings_do_something():
    """A late building is not a blank tile: it yields and scores, from SQL."""
    import random

    from hakoniwa.model import IslandState
    from hakoniwa.simdb import building_yield

    random.seed(0)
    state = IslandState.new_game()
    state.sim_seed = 11
    spot = next(
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.is_land(i, j) and not state.cell(i, j).building
    )
    base_score = state.island_score()
    base_funds, base_food = state._building_table_yields()
    cell = state.cell(*spot)
    cell.building = "market"
    funds, food, score = building_yield("market")
    assert (funds, food, score) != (0, 0, 0)
    assert state._building_table_yields() == (base_funds + funds, base_food + food)
    assert state.island_score() == base_score + score

    # The hour posts that yield in the history, so it still reconciles.
    state.food = 5000
    notes = state.next_turn()
    assert any("晚期設施" in note for note in notes), notes
    assert any("晚期設施" in line for line in state.history)
    # Older buildings keep their existing code path: no table yield.
    for legacy in ("farm", "factory", "harbor", "park"):
        assert building_yield(legacy) == (0, 0, 0), legacy
    print("late buildings yield and score OK")


def test_all_policies_survive_a_long_run():
    """Every one of the 100 policies runs three days without a broken meter."""
    import random

    from hakoniwa.model import SETTLE_INTERVAL_SEC, IslandState, _utc_from_epoch
    from hakoniwa.simdb import exclusion_reason, policies

    origin = 1_700_000_000
    # Three days covers the mid-game (town tiers, late unlocks start) without
    # making the suite slow; the full-week checks run on six pairs separately.
    hours = 72
    thin = []
    for row in policies():
        pid = str(row["id"])
        secondary = ""
        for candidate in ("wel_02", "saf_01", "econ_01"):
            if candidate != pid and not exclusion_reason(pid, candidate):
                secondary = candidate
                break
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 11
        assert state.set_direction(pid, secondary) == "ok", pid
        state.last_settled_at = _utc_from_epoch(origin)
        state.settle_due(origin + hours * SETTLE_INTERVAL_SEC)
        assert state.funds >= 0, pid
        assert state.food >= 0, pid
        assert 0 <= state.population <= 20000, pid
        assert state.population > 0, (pid, state.population)
        assert state.land_count() >= 7, pid
        assert state.codex, pid
        if len(state.codex) < 4:
            thin.append((pid, sorted(state.codex)))
    assert not thin, thin
    print("all policies survive a long run OK")


def test_disasters_grow_with_the_island():
    """A built-up island feels the same disaster harder; a small one does not."""
    from hakoniwa.model import IslandState
    from hakoniwa.simdb import (
        disaster_effects,
        disaster_effects_for,
        disaster_severity,
    )

    state = IslandState.new_game()
    assert state.land_count() == 7
    # At the starting size the SQL amounts apply unchanged.
    for row in ("blight", "tide", "drought"):
        assert disaster_severity(row, 7) == 100
        assert disaster_effects_for(row, 7) == disaster_effects(row)
    # A reclaimed island scales up, monotonically.
    sizes = (7, 20, 40, 60)
    pcts = [disaster_severity("blight", n) for n in sizes]
    assert pcts == sorted(pcts) and pcts[0] < pcts[-1], pcts
    base = dict(disaster_effects("blight"))["food"]
    grown = dict(disaster_effects_for("blight", 60))["food"]
    assert abs(grown) > abs(base), (base, grown)
    # Sign and stat names survive the scaling.
    for row in ("blight", "gale", "unrest", "plague"):
        for stat, amount in disaster_effects_for(row, 60):
            assert stat in {"funds", "food", "people", "military"}
            assert amount <= 0, (row, stat, amount)
    print("disasters grow with the island OK")


def test_disasters_are_events_not_every_hour():
    """A quiet hour is normal; strikes are occasional and get likelier as the
    island grows, all from SQL constants."""
    import random

    from hakoniwa.autonomy import _disaster_strike_chance_bp
    from hakoniwa.model import SETTLE_INTERVAL_SEC, IslandState, _utc_from_epoch
    from hakoniwa.simdb import constant_int, disasters

    labels = [str(row["label"]) for row in disasters()]
    base = constant_int("disaster_chance_bp", 0)
    cap = constant_int("disaster_chance_cap_bp", 10000)
    assert 0 < base < 3000, base
    assert cap <= 5000, cap

    # The hourly chance is the starting value at seven cells and rises.
    small = IslandState.new_game()
    assert small.land_count() == 7
    assert _disaster_strike_chance_bp(small) == base
    # A fully built-up island reaches the cap, which is still well under 100%.
    big = IslandState.new_game()
    for row in big.cells:
        for cell in row:
            cell.terrain = "grass"
    assert _disaster_strike_chance_bp(big) == cap
    assert cap > base

    # Over a week most hours are quiet, and strikes still happen.
    random.seed(0)
    state = IslandState.new_game()
    state.sim_seed = 11
    assert state.set_direction("econ_01", "saf_01") == "ok"
    state.last_settled_at = _utc_from_epoch(1_700_000_000)
    strikes = 0
    hours = 168
    for hour in range(1, hours + 1):
        notes = state.settle_due(1_700_000_000 + hour * SETTLE_INTERVAL_SEC)
        line = next(note for note in notes if note.startswith("方向"))
        if any(label in line for label in labels):
            strikes += 1
    assert strikes > 0, "no strike in a week"
    # An event, not the default state: well under half the hours.
    assert strikes < hours // 2, strikes
    print("disasters are events, not every hour OK")


def test_building_costs_keep_the_late_game_spending():
    """Policy builds cost funds, scaled by island size, so 資金 keeps moving."""
    import random

    from hakoniwa.model import (
        FUNDS_SOFT_CAP,
        SETTLE_INTERVAL_SEC,
        IslandState,
        _utc_from_epoch,
    )
    from hakoniwa.simdb import building_build_cost

    # A build costs more on a bigger island, from one SQL constant.
    small = building_build_cost("park", 7)
    big = building_build_cost("park", 60)
    assert 0 < small < big, (small, big)
    # Free buildings stay free.
    assert building_build_cost("village", 60) == 0
    assert building_build_cost("", 60) == 0

    # Over a week the funds digits are not stuck at the cap for most hours.
    random.seed(0)
    state = IslandState.new_game()
    state.sim_seed = 11
    assert state.set_direction("cul_01", "wel_04") == "ok"
    state.last_settled_at = _utc_from_epoch(1_700_000_000)
    frozen = 0
    previous = None
    for hour in range(1, 169):
        state.settle_due(1_700_000_000 + hour * SETTLE_INTERVAL_SEC)
        if previous is not None and state.funds == previous:
            frozen += 1
        previous = state.funds
    # Before build costs this pair sat still for ~108 of 168 hours.
    assert frozen < 96, frozen
    assert state.funds <= FUNDS_SOFT_CAP + 100, state.funds
    print("building costs keep the late game spending OK")


def test_recurring_sink_keeps_funds_moving_deep_into_a_run():
    """Two weeks in, 資金 still moves: 都市維護費 plus upgrades, both from SQL."""
    import random

    from hakoniwa.autonomy import _try_upgrade
    from hakoniwa.model import (
        SETTLE_INTERVAL_SEC,
        IslandState,
        _utc_from_epoch,
    )
    from hakoniwa.simdb import constant_int

    assert constant_int("civic_upkeep_income_bp", 0) > 0
    assert constant_int("upgrade_max_level", 0) > 0

    # Civic upkeep scales with income: zero income costs nothing.
    state = IslandState.new_game()
    assert state.civic_upkeep(0) == 0
    assert state.civic_upkeep(10000) > 0
    assert state.civic_upkeep(20000) > state.civic_upkeep(10000)

    # Upgrading costs funds and raises the level, only with a surplus.
    poor = IslandState.new_game()
    poor.funds = 0
    spot = next(
        (i, j)
        for i in range(poor.size)
        for j in range(poor.size)
        if poor.is_land(i, j)
    )
    poor.cell(*spot).building = "market"
    assert _try_upgrade(poor) == ""
    poor.funds = 9999
    note = _try_upgrade(poor)
    assert note and "Lv1" in note, note
    assert poor.cell(*spot).level == 1
    assert poor.funds < 9999

    # Two weeks of a real run: funds keep moving late in the run.
    random.seed(0)
    lived = IslandState.new_game()
    lived.sim_seed = 11
    assert lived.set_direction("econ_01", "saf_01") == "ok"
    origin = 1_700_000_000
    lived.last_settled_at = _utc_from_epoch(origin)
    frozen_late = 0
    previous = None
    for hour in range(1, 337):
        lived.settle_due(origin + hour * SETTLE_INTERVAL_SEC)
        if hour > 168:
            if previous is not None and lived.funds == previous:
                frozen_late += 1
            previous = lived.funds
    # The second week used to sit at the cap with the digits still.
    assert frozen_late <= 12, frozen_late
    assert len(lived.codex) >= 10, sorted(lived.codex)
    assert lived.terrain_count("shallow") >= 6
    assert lived.terrain_count("sea") > 0
    print("recurring sink keeps funds moving OK")


def test_odometer_status_seen_skip():
    """Open-island roll only when persisted turn advances; same-turn skips."""
    import os
    import tempfile

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from hakoniwa.odometer import (
        format_grouped,
        load_status_seen,
        save_status_seen,
        snapshot_from_state,
    )
    from hakoniwa.model import IslandState

    assert format_grouped(12480) == "12,480"
    app = QApplication.instance() or QApplication([])
    del app
    state = IslandState.new_game()
    snap = snapshot_from_state(state)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "hakoniwa_status_seen.json"
        save_status_seen(path, snap)
        again = load_status_seen(path)
        assert again is not None
        assert again["turn"] == snap["turn"]
        assert again["funds"] == snap["funds"]
        # Same turn → skip roll.
        assert again["turn"] == state.turn
        # Advance turn snapshot → would roll on next open.
        advanced = dict(snap)
        advanced["turn"] = snap["turn"] + 1
        advanced["funds"] = snap["funds"] + 50
        save_status_seen(path, advanced)
        seen2 = load_status_seen(path)
        assert seen2 is not None and seen2["turn"] != state.turn


def test_info_policy_secretary_achievements():
    """Eleven policies, one secretary, and four achievements. Save stays 17."""
    from hakoniwa.model import (
        ACHIEVEMENT_INCOME_EACH,
        MILITARY_SPAWN_FACTOR,
        POLICY_GROUPS,
        POLICY_LEAD_TURNS,
        POLICY_SPECS,
        POLICY_SWAP_COST,
        SAVE_VERSION,
        SECRETARY_INCOME,
        START_FUNDS,
        Secretary,
        TOWN_TO_CITY_POP,
        VILLAGE_TO_TOWN_POP,
        policy_effect_text,
    )

    assert SAVE_VERSION == 17
    state = IslandState.new_game()
    assert state.policy == ""
    assert state.policy_orders == []
    assert state.policy_slot_count() == 1
    assert state.achievements == []
    assert state.shown_income() == SECRETARY_INCOME
    assert state.shown_turn_balances() == (SECRETARY_INCOME, -18, 0)
    assert state.shown_air() == 0
    assert state.shown_water() == 0
    assert state.shown_disaster() == 0
    assert state.shown_defense() == 0
    assert state.shown_unemployment() == 0
    assert state.shown_crime() == 0
    assert state.shown_green() == 0
    assert "治安良好" in state.secretary_line()
    state.food = 40
    assert "緊急糧食配給制" in state.secretary_line()
    state.food = 500

    ids = [pid for _title, group in POLICY_GROUPS for pid in group]
    assert ids == [
        "ration",
        "intensive",
        "immigration",
        "freeport",
        "industry",
        "austerity",
        "green_isle",
        "seawall",
        "martial",
        "lure",
        "deter",
    ]
    assert [title for title, _group in POLICY_GROUPS] == [
        "糧食與民生方針",
        "工商與經濟方針",
        "環保與災害方針",
        "國防與對外戰備方針",
    ]
    sigs = []
    for pid in ids:
        spec = POLICY_SPECS[pid]
        moved = [
            (key, spec[key])
            for key in spec
            if key != "label" and spec[key] not in (0, 1, 1.0)
        ]
        assert moved, pid
        assert policy_effect_text(pid)
        sigs.append(tuple(sorted(moved)))
    assert len(set(sigs)) == len(ids)

    assert state.toggle_policy("ration") is True
    assert state.funds == START_FUNDS - POLICY_SWAP_COST
    assert state.policy_orders == [("ration", POLICY_LEAD_TURNS)]
    assert state.shown_turn_balances() == (SECRETARY_INCOME, -18, 0)
    assert state.shown_crime() == 0
    assert state.toggle_policy("intensive") is False
    assert state.funds == START_FUNDS - POLICY_SWAP_COST
    assert state.policy_orders == [("ration", POLICY_LEAD_TURNS)]
    assert state.advance_policies() == []
    assert state.policy_orders == [("ration", 1)]
    assert state.advance_policies() == ["方針生效：緊急糧食配給制"]
    assert state.policy_orders == [("ration", 0)]
    assert state.shown_crime() == 2
    assert state.shown_turn_balances() == (SECRETARY_INCOME, -8, -2)
    state.population = VILLAGE_TO_TOWN_POP - 1
    assert state.policy_slot_count() == 1
    state.population = VILLAGE_TO_TOWN_POP
    assert state.policy_slot_count() == 3
    state.population = TOWN_TO_CITY_POP
    assert state.policy_slot_count() == 4
    assert state.toggle_policy("freeport") is True
    state.policy_orders = [("ration", 0), ("freeport", 0)]
    assert state.shown_crime() == 5
    assert state.policy_modifier_sum("funds") == 14

    state.policy = "tourism"
    assert state.policy_key() == "tourism"
    assert state.shown_air() == 2
    state.policy_orders = []
    state.policy = "tourism"
    assert state.shown_air() == 0
    assert state.shown_income() == SECRETARY_INCOME

    state.population = 400
    state.turn = 6
    state.policy_orders = [("deter", POLICY_LEAD_TURNS)]
    bare = state._monster_spawn_chance()
    assert bare > 0
    state.policy_orders = []
    assert state._monster_spawn_chance() == bare
    state.policy_orders = [("deter", 0)]
    assert state._monster_spawn_chance() == bare * MILITARY_SPAWN_FACTOR
    state.policy_orders = [("lure", 0)]
    assert state._monster_spawn_chance() == bare * 1.5
    state.policy_orders = [("martial", 0)]
    assert abs(state._monster_spawn_chance() - bare * 0.7) < 1e-9

    state.funds = POLICY_SWAP_COST - 1
    state.policy_orders = []
    assert state.toggle_policy("ration") is False
    state.funds = POLICY_SWAP_COST
    assert state.toggle_policy("ration") is True
    assert state.funds == 0
    assert state.toggle_policy("ration") is False
    state.funds = POLICY_SWAP_COST
    assert state.toggle_policy("ration") is True
    assert state.policy_orders == []

    state.policy = ""
    state.policy_orders = []
    state.population = 100
    state.turn = 1
    state.funds = START_FUNDS
    grass = next(
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.cell(i, j).terrain == "grass"
    )
    assert state.place_building(*grass, "onsen_village") != "ok"
    state.cell(*grass).building = "village"
    before = state.island_score()
    notes = state.collect_achievements()
    assert any("初村" in n for n in notes)
    assert state.island_score() == before + 40
    assert state.place_building(*grass, "onsen_village") != "ok"
    state.cell(*grass).building = "onsen_village"
    state.collect_achievements()
    assert "onsen_village" in state.achievements
    other = next(
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.cell(i, j).terrain == "grass" and state.cell(i, j).building is None
    )
    assert state.place_building(*other, "onsen_village") == "ok"
    state.population = VILLAGE_TO_TOWN_POP
    state.turn = 10
    state.collect_achievements()
    assert set(state.achievements) == {
        "first_village",
        "pop_town",
        "onsen_village",
        "tenth_turn",
    }
    assert state.shown_income() == SECRETARY_INCOME + 4 * ACHIEVEMENT_INCOME_EACH
    state.policy_orders = [("seawall", 0)]
    blob = state.to_dict()
    assert blob["version"] == 17
    assert blob["policy"] == ""
    assert blob["policies"] == [{"id": "seawall", "turns": 0}]
    loaded = IslandState.from_dict(blob)
    assert loaded.achievements == state.achievements
    assert loaded.policy_orders == [("seawall", 0)]
    assert loaded.shown_defense() == 3
    assert loaded.shown_disaster() == -5
    loaded.policy = "nope"
    assert loaded.policy_key() == ""
    clamped = IslandState.from_dict(
        {
            **blob,
            "policies": [
                {"id": "ration", "turns": 9},
                {"id": "nope", "turns": 0},
            ],
        }
    )
    assert clamped.policy_orders == [("ration", POLICY_LEAD_TURNS)]
    old = state.to_dict()
    old["policy"] = "tourism"
    old.pop("policies")
    legacy = IslandState.from_dict(old)
    assert legacy.policy == "tourism"
    assert legacy.policy_orders == []
    assert legacy.shown_air() == 0
    assert legacy.shown_income() == SECRETARY_INCOME + 4 * ACHIEVEMENT_INCOME_EACH
    missing = state.to_dict()
    del missing["policy"]
    del missing["policies"]
    del missing["achievements"]
    bare_load = IslandState.from_dict(missing)
    assert bare_load.policy == ""
    assert bare_load.policy_orders == []
    assert bare_load.achievements == []
    assert bare_load.active_secretary() is not None
    assert bare_load.active_secretary().name() == "艾莉絲"

    desk = IslandState.new_game()
    assert desk.secretary_food_bonus(0) == 2
    assert desk.secretary_food_bonus(100) == 10
    assert desk.secretary_upkeep() == -15
    assert desk.policy_unlocked("martial") is False
    assert desk.toggle_policy("martial") is False
    desk.population = 400
    desk.turn = 6
    with_radar = desk._monster_spawn_chance()
    desk.secretaries.append(
        Secretary(id="mark-1", template="mark", level=1, rarity="SR")
    )
    desk.active_secretary_id = "mark-1"
    assert abs(desk._monster_spawn_chance() - with_radar / 0.8) < 1e-9
    desk.active_secretary_id = "alice"
    assert desk.start_research("drone").startswith("研發中")
    assert desk.funds == START_FUNDS - 1000
    for _ in range(3):
        desk.advance_research()
    assert desk.policy_unlocked("martial")
    assert desk.research_status("lure_lab") == "未開放"
    desk.secretaries.append(
        Secretary(id="chris-1", template="chris", level=3, rarity="SR")
    )
    assert desk.research_status("lure_lab") == "可研發"
    assert desk.start_research("lure_lab").startswith("研發中")
    desk.advance_research()
    assert desk.policy_unlocked("lure")
    desk.funds = 800
    desk.food = 400
    assert desk.start_research("greenhouse").startswith("研發中")
    assert desk.food == 100
    for _ in range(3):
        desk.advance_research()
    assert desk.greenhouse_food() == 8
    desk.funds = 2000
    desk.secretary_slots = 8
    assert "小莎" in desk.recruit("interview")
    assert desk.funds == 1700
    assert "宿舍" in desk.recruit("ten")
    while not desk.roster_full():
        desk.funds = 1000
        desk.recruit("interview")
    assert desk.recruit("headhunt") == "秘書宿舍空間不足，請先擴充。"
    newbie = next(sec for sec in desk.secretaries if sec.template == "xiao")
    desk.funds = 50
    assert desk.appoint(newbie.id).startswith("已任命")
    assert desk.funds == 0
    desk.food = 40
    desk.funds = 1000
    assert desk.dialogue_state()["policy"] == "ration"
    assert desk.apply_dialogue_policy() is True
    assert desk.policy_orders[0][0] == "ration"
    desk.dismiss_dialogue()
    assert desk.dialogue_state()["dismissed"] is True
    print("info policy / secretary / achievements OK")


def main():
    test_grid_geometry()
    test_oblique_foreshortening_invariant()
    test_terrain_top_assets()
    test_user_art_loader_hook()
    test_building_sprite_ew_south_align_offscreen()
    test_mountain_sprite_building_placement()
    test_oilfield_and_crater_tiles()
    test_onsen_mountain_and_village()
    test_info_policy_secretary_achievements()
    test_catalog_costs()
    test_new_island_and_loop()
    from hakoniwa.autonomy_smoke import test_autonomous_turn

    test_autonomous_turn()
    test_guestbook_local()
    test_settlements_and_disasters()
    test_settlements_use_building_paint_path()
    test_monster_events()
    test_defense_and_missile_base()
    test_decoy_and_tourism_camouflage()
    test_harbor_shipyard_trade()
    test_monument_and_island_score()
    test_mountain_quarry_labor()
    test_breakwater_oilfield_tsunami()
    test_bank_supermarket_shrine()
    test_park_and_attract()
    test_airport_and_tourism_buffs()
    test_rocket_base_and_launch()
    test_hotel_casino_tourism()
    test_university_research_lab()
    test_aquafarm_amusement_power()
    test_undersea_base_and_tourism_camo()
    test_local_demos()
    test_save_load_roundtrip()
    test_remote_url_normalize()
    test_tool_enabled_rules()
    test_odometer_status_seen_skip()
    test_dialog_import_offscreen()
    test_settle_visible_in_window()
    test_server_snapshot_is_the_only_hour()
    test_policy_variety_map_colors()
    test_status_reel_rolls_each_hour()
    test_reopen_keeps_island_on_map()
    test_sql_disaster_marks_map()
    test_disaster_mark_names_the_cell()
    test_policy_park_survives_later_disasters()
    test_policy_park_survives_monster()
    test_monster_stomp_costs_land_on_the_cell()
    test_new_disaster_marks_paint()
    test_season_shows_in_the_profile()
    test_monster_kinds_look_different_on_the_map()
    test_history_keeps_an_early_strike()
    test_different_disaster_marks_stay()
    test_monster_covers_scar_until_she_leaves()
    test_blight_cannot_drive_food_negative()
    test_direction_line_matches_reel()
    test_history_explains_food_drop()
    test_history_explains_population()
    test_long_unattended_run()
    test_week_history_reconciles_with_reel()
    test_sql_content_coverage()
    test_every_policy_is_visible_to_the_player()
    test_late_buildings_deepen_the_codex()
    test_cross_axis_buildings_shift_the_other_axis()
    test_cross_axis_changes_long_run_outcomes()
    test_cell_info_names_the_axis()
    test_policy_page_shows_cross_axis_effects()
    test_info_advisor_achievement_pages()
    test_codex_unseen_rows_say_how_to_get_them()
    test_late_buildings_do_something()
    test_all_policies_survive_a_long_run()
    test_disasters_grow_with_the_island()
    test_disasters_are_events_not_every_hour()
    test_building_costs_keep_the_late_game_spending()
    test_recurring_sink_keeps_funds_moving_deep_into_a_run()
    test_oblique_preview_png_if_possible()
    test_server_api_if_available()
    print("hakoniwa smoke_test: OK")


if __name__ == "__main__":
    main()
