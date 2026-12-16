"""Headless checks for the idle direction turn.

Run: ``python -m hakoniwa.autonomy_smoke``

The numbers under test are whatever ``hakoniwa/sql/hakoniwa_sim.sql`` says.
A mutated in-memory copy proves the turn reads that database.
"""

from __future__ import annotations

import random

from hakoniwa.autonomy import direction_deltas, run_autonomous_turn, scale_amount
from hakoniwa.model import (
    SETTLE_CATCHUP_CAP,
    SETTLE_INTERVAL_SEC,
    IslandState,
    _parse_utc_iso,
    _utc_from_epoch,
)
from hakoniwa.simdb import (
    SQL_PATH,
    SQL_REPO_PATH,
    connect,
    reset_cache,
)


def _terrains(state: IslandState):
    return [[c.terrain for c in row] for row in state.cells]


def _buildings(state: IslandState):
    return tuple(
        (i, j, c.building)
        for i, row in enumerate(state.cells)
        for j, c in enumerate(row)
        if c.building
    )


def _play(seed: int, turns: int = 6):
    random.seed(0)
    state = IslandState.new_game()
    state.sim_seed = seed
    assert state.cycle_direction("econ_01") == "ok"
    assert state.cycle_direction("saf_01") == "ok"
    frames = []
    for _ in range(turns):
        notes = state.next_turn()
        frames.append(
            (
                state.funds,
                state.food,
                state.population,
                state.military,
                tuple(state.codex),
                _buildings(state),
                tuple(note for note in notes if note.startswith("方向")),
            )
        )
    return frames


def _test_one_settler_per_hour() -> None:
    """Server owns the hour while it is up. Local catch-up does not replay it."""
    from hakoniwa.session import reconcile_hour

    origin = 1_700_000_000
    base = IslandState.new_game()
    base.sim_seed = 4242
    base.set_direction("econ_01", "saf_01")
    base.last_settled_at = _utc_from_epoch(origin)
    start_turn = base.turn

    server = IslandState.from_dict(base.to_dict())
    server.settle_due(origin + SETTLE_INTERVAL_SEC)
    assert server.turn == start_turn + 1

    local = IslandState.from_dict(base.to_dict())
    shown, mode, notes = reconcile_hour(local, server, origin + SETTLE_INTERVAL_SEC)
    assert mode == "server"
    assert notes == []
    assert shown.turn == server.turn
    assert local.turn == start_turn
    assert shown.last_settled_at == server.last_settled_at

    # Same stamp, server down: the hour already played is not played again.
    displayed = IslandState.from_dict(shown.to_dict())
    again, mode, notes = reconcile_hour(displayed, None, origin + SETTLE_INTERVAL_SEC)
    assert mode == "offline"
    assert notes == []
    assert again.turn == server.turn

    # The next hour, while the server stays down, is exactly one local turn.
    caught, mode, notes = reconcile_hour(again, None, origin + 2 * SETTLE_INTERVAL_SEC)
    assert mode == "offline"
    assert caught.turn == server.turn + 1
    assert any(note.startswith("方向：") for note in notes)
    assert caught.building_count("breakwater") >= 1 or caught.codex
    repeat, mode, notes = reconcile_hour(caught, None, origin + 2 * SETTLE_INTERVAL_SEC)
    assert mode == "offline"
    assert notes == []
    assert repeat.turn == caught.turn

    # Client caught up while the server was down. Coming back must not replay.
    behind = IslandState.from_dict(server.to_dict())
    kept, mode, notes = reconcile_hour(caught, behind, origin + 2 * SETTLE_INTERVAL_SEC)
    assert mode == "local-ahead"
    assert notes == []
    assert kept is caught
    assert kept.turn == caught.turn


def variety_islands(hours: int = 6, seed: int = 11):
    """Several hours for three policy pairs. Buildings come from spawn_rules."""
    from hakoniwa.simdb import policy_row, spawn_rules

    pairs = (("econ_01", "saf_01"), ("mil_04", "fai_03"), ("cul_01", "wel_04"))
    origin = 1_700_000_000
    found = []
    for pair in pairs:
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = seed
        assert state.set_direction(*pair) == "ok"
        state.last_settled_at = _utc_from_epoch(origin)
        notes = state.settle_due(origin + hours * SETTLE_INTERVAL_SEC)
        axes = {policy_row(pid)["axis_id"] for pid in pair}
        allowed = {
            str(row["building_id"])
            for row in spawn_rules()
            if str(row["axis_id"]) in axes
        }
        buildings = {
            cell.building
            for row in state.cells
            for cell in row
            if cell.building in allowed
        }
        disasters = [
            note.split("；")[-1]
            for note in notes
            if note.startswith("方向")
        ]
        found.append(
            {
                "pair": pair,
                "state": state,
                "allowed": allowed,
                "buildings": buildings,
                "disasters": disasters,
                "notes": notes,
            }
        )
    return found


def _test_policy_variety() -> None:
    """Different SQL policies leave different map buildings and log disasters."""
    from collections import Counter

    from hakoniwa.simdb import policy_row

    runs = variety_islands()
    building_sets = []
    dominant = []
    for item in runs:
        assert item["buildings"], item["pair"]
        assert item["buildings"] <= item["allowed"]
        assert len(set(item["disasters"])) >= 1
        building_sets.append(frozenset(item["buildings"]))
        dominant.append(Counter(item["disasters"]).most_common(1)[0][0])
        loaded = IslandState.from_dict(item["state"].to_dict())
        assert (loaded.direction_primary, loaded.direction_secondary) == item["pair"]
        stamp = _parse_utc_iso(loaded.last_settled_at)
        assert stamp is not None
        extra = loaded.settle_due(stamp + SETTLE_INTERVAL_SEC)
        direction = next(note for note in extra if note.startswith("方向"))
        for pid in item["pair"]:
            assert str(policy_row(pid)["label"]) in direction
    assert len(set(building_sets)) == len(runs)
    assert len(set(dominant)) == len(runs)


def _test_reopen_keeps_settled_island() -> None:
    """Quit and reopen: same island, and missed hours are applied once."""
    from hakoniwa.save import load_island, save_island
    from hakoniwa.session import reconcile_hour

    pair = ("econ_10", "wel_05")
    origin = 1_700_000_000
    random.seed(0)
    original = IslandState.new_game()
    original.sim_seed = 11
    assert original.set_direction(*pair) == "ok"
    original.last_settled_at = _utc_from_epoch(origin)
    original.remember_building("park")
    grass = next(
        (i, j)
        for i in range(original.size)
        for j in range(original.size)
        if original.cell(i, j).terrain == "grass" and original.cell(i, j).building is None
    )
    assert original.place_building(*grass, "park") == "ok"
    start_turn = original.turn
    codex = list(original.codex)
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "island.json"
        save_island(original, path)
        loaded = load_island(path)
        assert loaded is not None
        assert (loaded.direction_primary, loaded.direction_secondary) == pair
        assert loaded.last_settled_at == original.last_settled_at
        assert loaded.codex == codex
        assert loaded.cell(*grass).building == "park"
        assert loaded.turn == start_turn

        # Server already played the two missed hours. Reopen displays that
        # and does not play them again.
        server = IslandState.from_dict(loaded.to_dict())
        server.settle_due(origin + 2 * SETTLE_INTERVAL_SEC)
        shown, mode, notes = reconcile_hour(
            IslandState.from_dict(loaded.to_dict()),
            server,
            origin + 2 * SETTLE_INTERVAL_SEC,
        )
        assert mode == "server"
        assert notes == []
        assert shown.turn == start_turn + 2
        assert (shown.direction_primary, shown.direction_secondary) == pair
        assert "park" in shown.codex
        reopened, mode, notes = reconcile_hour(
            IslandState.from_dict(shown.to_dict()),
            server,
            origin + 2 * SETTLE_INTERVAL_SEC,
        )
        assert mode == "server"
        assert notes == []
        assert reopened.turn == shown.turn

        # Server down: the local file catches up those two hours once.
        offline = IslandState.from_dict(loaded.to_dict())
        caught, mode, notes = reconcile_hour(
            offline, None, origin + 2 * SETTLE_INTERVAL_SEC
        )
        assert mode == "offline"
        assert caught.turn == start_turn + 2
        assert notes
        assert (caught.direction_primary, caught.direction_secondary) == pair
        assert "park" in caught.codex
        assert caught.cell(*grass).building == "park"
        save_island(caught, path)
        again = load_island(path)
        assert again is not None
        rested, mode, notes = reconcile_hour(
            again, None, origin + 2 * SETTLE_INTERVAL_SEC
        )
        assert mode == "offline"
        assert notes == []
        assert rested.turn == caught.turn
        assert rested.last_settled_at == caught.last_settled_at


def _test_hourly_settle() -> None:
    """The unattended clock runs the same sim. A key is not involved."""
    assert SETTLE_INTERVAL_SEC == 3600
    assert scale_amount(1, 50) == 1
    assert scale_amount(12, 50) == 6
    assert scale_amount(-3, 50) == -2
    primary_only = IslandState.new_game()
    primary_only.set_direction("econ_10", "")
    both = IslandState.new_game()
    both.set_direction("econ_10", "wel_05")
    only_delta = direction_deltas(primary_only)
    both_delta = direction_deltas(both)
    assert both_delta["food"] > only_delta["food"]
    assert both_delta["funds"] < only_delta["funds"]
    random.seed(0)
    state = IslandState.new_game()
    state.sim_seed = 4242
    assert state.cycle_direction("econ_01") == "ok"
    assert state.cycle_direction("saf_01") == "ok"
    last = _parse_utc_iso(state.last_settled_at)
    assert last is not None
    assert state.seconds_until_settle(last + 3599) == 1
    assert state.settle_due(last + 3599) == []
    assert state.turn == 1
    random.seed(0)
    notes = state.settle_due(last + 2 * SETTLE_INTERVAL_SEC)
    assert state.turn == 3
    assert any(note.startswith("方向：") for note in notes)
    assert _parse_utc_iso(state.last_settled_at) == last + 2 * SETTLE_INTERVAL_SEC
    assert state.settle_due(last + 2 * SETTLE_INTERVAL_SEC) == []
    terrains = [cell.terrain for row in state.cells for cell in row]
    assert "sea" in terrains and "shallow" in terrains

    def once(now: int):
        random.seed(0)
        island = IslandState.new_game()
        island.sim_seed = 4242
        island.last_settled_at = _utc_from_epoch(1_700_000_000)
        island.cycle_direction("econ_01")
        island.cycle_direction("saf_01")
        island.settle_due(now)
        return (
            island.turn,
            island.funds,
            island.food,
            island.population,
            island.military,
            tuple(island.codex),
        )

    assert once(1_700_000_000 + SETTLE_INTERVAL_SEC) == once(
        1_700_000_000 + SETTLE_INTERVAL_SEC
    )

    # A long gap catches up in capped slices, still on the same clock.
    random.seed(1)
    late = IslandState.new_game()
    late.sim_seed = 3
    late.direction_primary = "mil_04"
    origin = _parse_utc_iso(late.last_settled_at)
    assert origin is not None
    late.settle_due(origin + (SETTLE_CATCHUP_CAP + 10) * SETTLE_INTERVAL_SEC)
    assert late.turn == 1 + SETTLE_CATCHUP_CAP
    assert _parse_utc_iso(late.last_settled_at) == (
        origin + SETTLE_CATCHUP_CAP * SETTLE_INTERVAL_SEC
    )

    import tempfile
    from pathlib import Path

    from hakoniwa_server.store import IslandStore

    with tempfile.TemporaryDirectory() as tmp:
        store = IslandStore(Path(tmp))
        store._state.sim_seed = 7
        assert store._state.set_direction("econ_01", "saf_01") == "ok"
        stamp = _parse_utc_iso(store._state.last_settled_at)
        assert stamp is not None
        random.seed(0)
        settled, blob = store.settle_due(stamp + SETTLE_INTERVAL_SEC)
        assert blob["turn"] == 2
        assert any(note.startswith("方向") for note in settled)
        older = IslandState.from_dict(blob)
        older.turn = 1
        older.last_settled_at = _utc_from_epoch(stamp)
        older.direction_primary = "mil_04"
        older.direction_secondary = ""
        kept = store.replace(older)
        assert kept["turn"] == 2
        assert kept["direction_primary"] == "mil_04"
        msg, directed = store.set_direction("econ_01", "saf_01")
        assert msg == "ok"
        assert directed["turn"] == 2
        assert directed["direction_secondary"] == "saf_01"
        blocked, _blocked_island = store.set_direction("econ_01", "econ_02")
        assert blocked != "ok"
        assert store.snapshot()["direction_secondary"] == "saf_01"


def test_autonomous_turn() -> None:
    rng_state = random.getstate()
    try:
        _test_autonomous_turn()
        _test_monster_stomp_costs()
        _test_a_week_of_monster_stomps_all_cost()
        _test_monster_kinds_are_sql_driven()
        _test_stomp_food_budget()
        _test_seasons_turn_the_island()
        _test_new_content_is_visible()
    finally:
        reset_cache()
        random.setstate(rng_state)


def _test_autonomous_turn() -> None:
    assert SQL_PATH.is_file(), SQL_PATH
    assert SQL_REPO_PATH == "hakoniwa/sql/hakoniwa_sim.sql"
    con = connect()
    assert con.execute("SELECT COUNT(*) FROM axes").fetchone()[0] == 10
    assert con.execute("SELECT COUNT(*) FROM policies").fetchone()[0] == 100
    per_axis = con.execute(
        "SELECT COUNT(*) FROM policies GROUP BY axis_id"
    ).fetchall()
    assert [row[0] for row in per_axis] == [10] * 10
    missing = con.execute(
        """
        SELECT p.id FROM policies p
        LEFT JOIN policy_effects e ON e.policy_id = p.id
        WHERE e.policy_id IS NULL
        """
    ).fetchall()
    assert not missing
    assert con.execute("SELECT COUNT(*) FROM policy_exclusions").fetchone()[0] >= 10
    assert con.execute("SELECT COUNT(*) FROM spawn_rules").fetchone()[0] >= 20
    assert con.execute("SELECT COUNT(*) FROM disasters").fetchone()[0] >= 4
    assert con.execute(
        "SELECT COUNT(*) FROM disaster_mods WHERE axis_id = 'saf'"
    ).fetchone()[0] >= 1

    _test_one_settler_per_hour()
    _test_policy_variety()
    _test_reopen_keeps_settled_island()
    _test_hourly_settle()

    bare = IslandState.new_game()
    funds, food, military = bare.funds, bare.food, bare.military
    assert run_autonomous_turn(bare) == []
    assert (bare.funds, bare.food, bare.military) == (funds, food, military)

    blocked = IslandState.new_game()
    assert blocked.cycle_direction("econ_01") == "ok"
    assert blocked.cycle_direction("econ_02") != "ok"
    assert blocked.direction_secondary == ""
    assert blocked.cycle_direction("saf_01") == "ok"
    assert blocked.cycle_direction("econ_01") == "ok"
    assert blocked.direction_primary == "saf_01"
    assert blocked.direction_secondary == ""

    left = _play(4242)
    right = _play(4242)
    assert left == right
    assert any(frame[6] and frame[6][0].startswith("方向：") for frame in left)
    assert any(frame[4] or "自動建設" in frame[6][0] for frame in left if frame[6])

    quiet = IslandState.new_game()
    quiet.sim_seed = 11
    quiet.direction_primary = "mil_04"
    expected_military = direction_deltas(quiet)["military"]
    notes = quiet.next_turn()
    assert any(note.startswith("方向：專守防衛") for note in notes)
    assert quiet.military == expected_military

    land = IslandState.new_game()
    land.sim_seed = 5
    land.direction_primary = "econ_01"
    land.direction_secondary = "saf_01"
    before = _terrains(land)
    shallow = sum(cell == "shallow" for row in before for cell in row)
    sea = sum(cell == "sea" for row in before for cell in row)
    assert shallow > 0 and sea > 0
    run_autonomous_turn(land)
    assert _terrains(land) == before

    saved = IslandState.new_game()
    saved.sim_seed = 99
    saved.direction_primary = "mil_04"
    saved.direction_secondary = "wel_04"
    saved.remember_building("farm")
    loaded = IslandState.from_dict(saved.to_dict())
    assert loaded.sim_seed == 99
    assert loaded.direction_primary == "mil_04"
    assert loaded.direction_secondary == "wel_04"
    assert loaded.codex == ["farm"]

    try:
        live = connect()
        live.execute(
            """
            UPDATE policy_effects SET amount = 77
            WHERE policy_id = 'econ_01' AND stat = 'funds'
            """
        )
        reader = IslandState.new_game()
        reader.direction_primary = "econ_01"
        got = direction_deltas(reader)["funds"]
        rows = live.execute(
            """
            SELECT amount FROM policy_effects
            WHERE policy_id = 'econ_01' AND stat = 'funds'
            """
        ).fetchall()
        assert got == sum(int(row[0]) for row in rows) == 77

        live.execute("UPDATE sim_constants SET value = '100' WHERE key = 'secondary_percent'")
        reader.direction_secondary = "wel_05"
        both = direction_deltas(reader)
        primary_food = live.execute(
            """
            SELECT COALESCE(SUM(amount), 0) FROM policy_effects
            WHERE policy_id = 'econ_01' AND stat = 'food'
            """
        ).fetchone()[0]
        secondary_food = live.execute(
            """
            SELECT COALESCE(SUM(amount), 0) FROM policy_effects
            WHERE policy_id = 'wel_05' AND stat = 'food'
            """
        ).fetchone()[0]
        # 100% secondary, different axes: food is primary + secondary + axis bonus.
        axis_food = live.execute(
            """
            SELECT COALESCE(SUM(amount), 0) FROM axis_bonuses
            WHERE stat = 'food'
              AND ((axis_a = 'econ' AND axis_b = 'wel')
                   OR (axis_a = 'wel' AND axis_b = 'econ'))
            """
        ).fetchone()[0]
        pair_food = live.execute(
            """
            SELECT COALESCE(SUM(amount), 0) FROM policy_bonuses
            WHERE stat = 'food'
              AND ((policy_a = 'econ_01' AND policy_b = 'wel_05')
                   OR (policy_a = 'wel_05' AND policy_b = 'econ_01'))
            """
        ).fetchone()[0]
        assert both["food"] == int(primary_food) + int(secondary_food) + int(axis_food) + int(pair_food)

        live.execute("UPDATE disasters SET chance_bp = 0")
        # This hour is guaranteed to bring the chosen disaster: the base hourly
        # chance is low by design, so the fixture raises it explicitly.
        live.execute(
            "UPDATE sim_constants SET value = '10000' WHERE key = 'disaster_chance_bp'"
        )
        live.execute(
            "UPDATE sim_constants SET value = '10000' WHERE key = 'disaster_chance_cap_bp'"
        )
        live.execute("UPDATE disasters SET chance_bp = 10000 WHERE id = 'blight'")
        live.execute("DELETE FROM disaster_mods")
        hit = IslandState.new_game()
        hit.sim_seed = 1
        hit.direction_primary = "econ_01"
        hit_notes = run_autonomous_turn(hit)
        assert hit_notes and "蟲害" in hit_notes[0]

        live.execute(
            "INSERT INTO disaster_mods (disaster_id, axis_id, chance_delta_bp) VALUES ('blight', 'saf', -10000)"
        )
        missed = IslandState.new_game()
        missed.sim_seed = 1
        missed.direction_primary = "saf_01"
        missed_notes = run_autonomous_turn(missed)
        assert missed_notes and "蟲害" not in missed_notes[0]

        live.execute("DELETE FROM spawn_rules")
        live.execute(
            """
            INSERT INTO spawn_rules (
              id, building_id, axis_id, weight, chance_bp, min_turn, min_pop,
              requires_building, max_count
            ) VALUES (1, 'farm', 'econ', 1, 10000, 1, 0, '', 4)
            """
        )
        built = IslandState.new_game()
        built.sim_seed = 1
        built.direction_primary = "econ_04"
        spawned = run_autonomous_turn(built)
        assert built.building_count("farm") == 1
        assert "farm" in built.codex
        assert spawned and "自動建設農場" in spawned[0]
        assert _terrains(built)  # map still there
        assert sum(c.terrain == "shallow" for row in built.cells for c in row) == shallow
    finally:
        reset_cache()

    # Cache must be the file again, not the mutated copy.
    assert connect().execute(
        "SELECT amount FROM policy_effects WHERE policy_id = 'econ_01' AND stat = 'funds'"
    ).fetchone()[0] != 77
    print("autonomous turn OK")


def _test_monster_stomp_costs() -> None:
    """Every stomp costs something, from the tables, and scales with the island."""
    from hakoniwa.model import Monster
    from hakoniwa.monster_cost import (
        TARGET_FACILITY,
        TARGET_LAND,
        TARGET_MONUMENT,
        TARGET_PLAIN,
        TARGET_SAVED,
        apply_stomp_cost,
        cost_text,
        stomp_costs,
        target_for_cell,
    )
    from hakoniwa.simdb import monster_stomp_amount, monster_stomp_effects

    rows = list(monster_stomp_effects())
    assert len(rows) >= 9, len(rows)
    by_target = {}
    for row in rows:
        by_target.setdefault(str(row["target"]), []).append(row)
    assert set(by_target) == {
        TARGET_FACILITY,
        TARGET_PLAIN,
        TARGET_LAND,
        TARGET_MONUMENT,
        TARGET_SAVED,
    }, sorted(by_target)
    # Every target has at least one certain row, so no stomp is free.
    for target, target_rows in by_target.items():
        assert any(int(row["chance_bp"]) >= 10000 for row in target_rows), target

    # A policy building survives a stomp, but the stomp still costs.
    state = IslandState.new_game()
    spot = next(
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.can_place_building(i, j, "park")
    )
    cell = state.cell(*spot)
    cell.building = "park"
    cell.policy_spawn = True
    cell.level = 2
    state.funds = 5000
    state.food = 5000
    before = (state.funds, state.food)
    monster = Monster(i=spot[0], j=spot[1])
    notes = state._stomp_cell(spot[0], spot[1], monster)
    assert state.cell(*spot).building == "park", "a policy building must stay"
    assert any("受創仍在" in note for note in notes), notes
    cost_note = next(note for note in notes if "踐踏" in note)
    assert "資金 -" in cost_note, cost_note
    assert state.funds < before[0], (before, state.funds)
    assert state.food < before[1], (before, state.food)
    assert state.cell(*spot).struck_cost, "the cell has to keep the landed cost"

    # The landed numbers in the line are the numbers the meters moved.
    import re

    funds_shown = int(re.search(r"資金 -(\d+)", cost_note).group(1))
    food_shown = int(re.search(r"糧食 -(\d+)", cost_note).group(1))
    assert funds_shown == before[0] - state.funds, cost_note
    assert food_shown == before[1] - state.food, cost_note

    # Losses grow with the island: the same row pays more at 60 cells.
    facility_row = next(
        row for row in rows if str(row["target"]) == TARGET_FACILITY
        and str(row["stat"]) == "funds"
    )
    small = monster_stomp_amount(facility_row, 7, 0, 5000)
    big = monster_stomp_amount(facility_row, 60, 30, 5000)
    assert big > small * 3, (small, big)
    # Floors hold at the bottom, caps at the top.
    floor = int(facility_row["floor_abs"])
    assert monster_stomp_amount(facility_row, 7, 0, 1) >= floor
    cap = int(facility_row["cap_abs"])
    assert monster_stomp_amount(facility_row, 200, 200, 9999) <= cap
    # A share cap keeps one stomp from emptying the meter.
    share = int(facility_row["cap_share_bp"])
    assert monster_stomp_amount(facility_row, 60, 30, 20) <= max(floor, 20 * share // 10000)

    # A bare cell still costs, and a hand-built building costs more than land.
    bare = IslandState.new_game()
    bare.funds = 3000
    bare.food = 3000
    land_spot = next(
        (i, j)
        for i in range(bare.size)
        for j in range(bare.size)
        if bare.is_land(i, j) and not bare.cell(i, j).building
    )
    assert target_for_cell(bare.cell(*land_spot), False, False) == TARGET_LAND
    landed = apply_stomp_cost(bare, bare.cell(*land_spot), TARGET_LAND)
    assert cost_text(landed), landed
    assert bare.funds < 3000 and bare.food < 3000, (bare.funds, bare.food)

    # The SQL is the source: an emptied table makes a stomp free again.
    live = connect()
    saved = [tuple(row) for row in live.execute("SELECT * FROM monster_stomp_effects")]
    live.execute("DELETE FROM monster_stomp_effects")
    try:
        quiet = IslandState.new_game()
        quiet.funds = 3000
        assert stomp_costs(quiet, TARGET_FACILITY) == []
    finally:
        for row in saved:
            live.execute(
                """
                INSERT INTO monster_stomp_effects (
                  id, target, stat, amount, scale_bp_per_land,
                  scale_bp_per_building, floor_abs, cap_abs, cap_share_bp,
                  chance_bp
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                row,
            )
        assert len(list(monster_stomp_effects())) == len(saved)


def _test_a_week_of_monster_stomps_all_cost() -> None:
    """Over a week, almost no stomp lands with zero loss, and the island lives."""
    from hakoniwa.monster_cost import TARGET_SAVED

    pairs = (("econ_01", "saf_01"), ("cul_01", "wel_04"), ("sci_02", "pop_01"))
    original = IslandState._stomp_cell
    totals = {"stomps": 0, "free": 0, "funds": 0, "food": 0, "levels": 0}

    def probe(self, i, j, monster):
        before = (self.funds, self.food, self.population, sum(
            int(c.level) for row in self.cells for c in row
        ))
        notes = original(self, i, j, monster)
        after = (self.funds, self.food, self.population, sum(
            int(c.level) for row in self.cells for c in row
        ))
        totals["stomps"] += 1
        if before == after:
            totals["free"] += 1
        assert any("踐踏" in note for note in notes), notes
        return notes

    IslandState._stomp_cell = probe
    try:
        for pair in pairs:
            random.seed(0)
            state = IslandState.new_game()
            state.sim_seed = 11
            assert state.set_direction(*pair) == "ok"
            state.last_settled_at = _utc_from_epoch(1_700_000_000)
            state.settle_due(1_700_000_000 + 168 * SETTLE_INTERVAL_SEC)
            assert state.funds >= 0 and state.food >= 0, pair
            assert state.population > 0, pair
    finally:
        IslandState._stomp_cell = original

    assert totals["stomps"] > 100, totals
    share = totals["free"] / totals["stomps"]
    assert share < 0.10, totals
    print(
        f"monster stomps all cost something OK "
        f"({totals['free']}/{totals['stomps']} free)"
    )


def _test_seasons_turn_the_island() -> None:
    """The season cycle is SQL data, covers a week, and moves yields and odds."""
    from hakoniwa.autonomy import _adjusted_chance, _disaster_strike_chance_bp
    from hakoniwa.season import (
        change_note,
        current_season,
        disaster_weight_delta,
        scaled_yield,
        season_line,
        sum_max_hours,
    )
    from hakoniwa.simdb import disasters, season_cycle

    rows = list(season_cycle())
    assert len(rows) >= 4, len(rows)
    # One full cycle is a week, so a 168-hour run passes through every season.
    assert sum_max_hours() == 168, sum_max_hours()
    labels = [str(row["label"]) for row in rows]
    assert len(set(labels)) == len(labels), labels
    assert {str(row["id"]) for row in rows} == {"spring", "summer", "autumn", "winter"}

    def season_at(turn: int) -> str:
        probe = IslandState.new_game()
        probe.turn = turn
        row = current_season(probe)
        assert row is not None
        return str(row["id"])

    assert season_at(1) == "spring"
    assert season_at(42) == "spring"
    assert season_at(43) == "summer"
    assert season_at(85) == "autumn"
    assert season_at(127) == "winter"
    assert season_at(169) == "spring"

    # The first season is neutral: numbers match a table-less run exactly.
    neutral = IslandState.new_game()
    neutral.turn = 1
    assert scaled_yield(neutral, 600, "funds") == 600
    assert scaled_yield(neutral, 600, "food") == 600

    # Autumn feeds better than winter, and spring's tax equals the base.
    autumn = IslandState.new_game()
    autumn.turn = 90
    winter = IslandState.new_game()
    winter.turn = 130
    assert scaled_yield(autumn, 600, "food") > scaled_yield(winter, 600, "food")
    assert scaled_yield(autumn, 600, "funds") < scaled_yield(neutral, 600, "funds")

    # Seasons shift the hourly disaster chance, and which disaster is likelier.
    assert _disaster_strike_chance_bp(winter) != _disaster_strike_chance_bp(neutral)
    summer = IslandState.new_game()
    summer.turn = 60
    assert str(current_season(summer)["id"]) == "summer"
    rows_d = list(disasters())
    tide_weight = {
        tag: _adjusted_chance(state, next(r for r in rows_d if str(r["id"]) == "tide"), set())
        for tag, state in (("spring", neutral), ("summer", summer), ("winter", winter))
    }
    assert tide_weight["summer"] > tide_weight["spring"], tide_weight
    assert tide_weight["winter"] < tide_weight["spring"], tide_weight
    plague_weight = {
        tag: _adjusted_chance(state, next(r for r in rows_d if str(r["id"]) == "plague"), set())
        for tag, state in (("spring", neutral), ("winter", winter))
    }
    assert plague_weight["winter"] > plague_weight["spring"], plague_weight
    assert disaster_weight_delta(winter, "tide") < 0
    assert disaster_weight_delta(neutral, "tide") == 0

    # The change is announced once, and the profile page shows the season.
    assert change_note(neutral) == ""
    first_autumn = IslandState.new_game()
    first_autumn.turn = 85
    assert "季節轉為秋" in change_note(first_autumn), change_note(first_autumn)
    assert change_note(autumn) == ""
    line = season_line(autumn)
    assert "季節：秋" in line and "小時" in line, line

    # A week's history contains every change, and the labels are readable.
    random.seed(0)
    lived = IslandState.new_game()
    lived.sim_seed = 11
    assert lived.set_direction("econ_01", "saf_01") == "ok"
    lived.last_settled_at = _utc_from_epoch(1_700_000_000)
    lived.settle_due(1_700_000_000 + 168 * SETTLE_INTERVAL_SEC)
    changes = [line for line in lived.history if "季節轉為" in line]
    assert len(changes) >= 3, changes
    for label in ("夏", "秋", "冬"):
        assert any(f"季節轉為{label}" in line for line in changes), (label, changes)
    print(f"seasons turn the island OK ({len(changes)} changes in a week)")


def _test_new_content_is_visible() -> None:
    """The added disasters and late buildings reach the map, the log, and 圖鑑."""
    from hakoniwa.model import BUILDINGS, SPAWN_ONLY_BUILDINGS, IslandState
    from hakoniwa.simdb import (
        building_yield,
        disaster_effects,
        disaster_severity,
        disaster_visual,
        disasters,
        spawn_rules,
    )

    for disaster_id, label in (("salting", "鹽害"), ("exodus", "離島潮")):
        visual = disaster_visual(disaster_id)
        assert visual is not None, disaster_id
        assert str(visual["label"]) == label
        assert str(visual["mark_shape"]) in ("cross", "tri"), visual["mark_shape"]
        assert disaster_effects(disaster_id), disaster_id
        assert disaster_severity(disaster_id, 60) > disaster_severity(disaster_id, 7), (
            disaster_id
        )

    # Every disaster still paints a different color.
    colors = set()
    for row in disasters():
        visual = disaster_visual(str(row["id"]))
        colors.add(
            (int(visual["mark_r"]), int(visual["mark_g"]), int(visual["mark_b"]))
        )
    assert len(colors) == len(list(disasters()))

    # The third-tier buildings are spawn-only, gated, and do something.
    for kind in ("solar_farm", "metro", "sky_port"):
        assert kind in SPAWN_ONLY_BUILDINGS, kind
        assert kind in BUILDINGS, kind
        rows = [row for row in spawn_rules() if str(row["building_id"]) == kind]
        assert rows, kind
        assert all(int(row["min_land"]) >= 26 for row in rows), kind
        assert all(str(row["requires_building"]) for row in rows), kind
        funds, food, score = building_yield(kind)
        assert (funds, food, score) != (0, 0, 0), kind
        assert score > 0, kind

    # A week of play shows the new disasters in the kept history.
    random.seed(0)
    state = IslandState.new_game()
    state.sim_seed = 11
    assert state.set_direction("cul_01", "wel_04") == "ok"
    state.last_settled_at = _utc_from_epoch(1_700_000_000)
    state.settle_due(1_700_000_000 + 168 * SETTLE_INTERVAL_SEC)
    marks = {cell.mark for row in state.cells for cell in row if cell.mark}
    assert marks, "a week left no disaster mark"
    history = "\n".join(state.history)
    assert "鹽害" in history or "離島潮" in history, history[-400:]
    print("new content reaches the player OK")


def _test_monster_kinds_are_sql_driven() -> None:
    """Four kinds, each with its own behaviour, all read from the tables."""
    from hakoniwa import monster_cost as mc
    from hakoniwa.model import MONSTERS, IslandState, Monster
    from hakoniwa.simdb import (
        connect,
        monster_rows,
        monster_stomp_scale,
    )

    rows = list(monster_rows())
    assert len(rows) >= 4, len(rows)
    ids = [str(row["id"]) for row in rows]
    assert len(set(ids)) == len(ids), ids
    # The fallback dict `model.MONSTERS` exists only for a tree without SQL, but
    # every SQL row must be paintable, so the key sets have to agree.
    assert set(ids) == set(MONSTERS), (set(ids) ^ set(MONSTERS))

    labels = set()
    colors = set()
    glyphs = set()
    behaviours = set()
    for row in rows:
        kind = str(row["id"])
        label = str(row["label"])
        assert label and label not in labels, label
        labels.add(label)
        color = (int(row["color_r"]), int(row["color_g"]), int(row["color_b"]))
        assert color not in colors, (kind, color)
        colors.add(color)
        glyphs.add(str(row["glyph"]))
        behaviours.add((int(row["move_bp"]), int(row["dwell_turns"])))
        assert str(row["blurb"]), kind

        monster = Monster(kind=kind)
        assert monster.label() == label
        assert monster.color() == color
        assert monster.glyph() == str(row["glyph"])
        assert monster.move_bp() == int(row["move_bp"])
        assert monster.dwell_turns() == int(row["dwell_turns"])
        assert monster.blurb() == str(row["blurb"])
    # Each kind looks different and moves differently.
    assert len(glyphs) >= 3, glyphs
    assert len(behaviours) >= 3, behaviours

    # Their stomp profiles differ, and every kind leaves a real cost.
    profiles = {}
    for kind in ids:
        profiles[kind] = tuple(
            monster_stomp_scale(kind, stat) for stat in ("funds", "food", "level")
        )
        assert monster_stomp_scale(kind, "funds") > 0, kind
    assert len(set(profiles.values())) >= 3, profiles
    # A food-only kind and a facility-levelling kind exist and are opposites.
    food_only = [
        k for k, p in profiles.items() if p[1] > p[0] and p[2] == 0
    ]
    level_hitters = [k for k, p in profiles.items() if p[2] > 10000]
    assert food_only, profiles
    assert level_hitters, profiles

    # A stomp by each kind costs something, and the profiles show up in what.
    for kind in ids:
        state = IslandState.new_game()
        state.funds = 4000
        state.food = 4000
        spot = next(
            (i, j)
            for i in range(state.size)
            for j in range(state.size)
            if state.can_place_building(i, j, "park")
        )
        cell = state.cell(*spot)
        cell.building = "park"
        cell.policy_spawn = True
        cell.level = 3
        notes = state._stomp_cell(spot[0], spot[1], Monster(kind=kind, i=spot[0], j=spot[1]))
        assert any("踐踏" in note for note in notes), (kind, notes)
        assert state.funds < 4000, (kind, "no funds cost")
        assert state.cell(*spot).building == "park", kind

    # A loiterer hits funds harder than the plain one; a gleaner hits food harder.
    plain = monster_stomp_scale("inora", "funds")
    heavy = max(monster_stomp_scale(kind, "funds") for kind in ids)
    assert heavy > plain * 2, (plain, heavy)

    # The mix widens with population, and the early island only sees the first
    # kind: everything comes from min_turn / min_pop / spawn_weight.
    early = IslandState.new_game()
    early.turn = 1
    early.population = 0
    assert mc.spawnable_kinds(early) == []
    grown = IslandState.new_game()
    grown.turn = 20
    grown.population = 900
    unlocked = {kind for kind, _weight in mc.spawnable_kinds(grown)}
    assert len(unlocked) >= 3, unlocked
    seen = set()
    for turn in range(1, 200):
        probe = IslandState.new_game()
        probe.turn = turn
        probe.population = 900
        seen.add(mc.pick_kind(mc._kind_rng(11, turn), probe))
    assert len(seen) >= 3, seen

    # A kind that walks slower stays put more often, and a dwell leaves on time.
    stayer = IslandState.new_game()
    stayer.turn = 20
    stayer.population = 900
    spot = next(
        (i, j)
        for i in range(stayer.size)
        for j in range(stayer.size)
        if stayer.is_land(i, j)
    )
    slow = Monster(kind="loiterer", i=spot[0], j=spot[1])
    stayer.monsters = [slow]
    start = (slow.i, slow.j)
    random.seed(0)
    for _ in range(3):
        stayer._advance_monsters()
    assert (slow.i, slow.j) == start, "a move_bp = 0 kind must not wander"
    notes = []
    for _ in range(slow.dwell_turns() + 2):
        if not stayer.monsters:
            break
        notes = stayer._advance_monsters()
    assert not stayer.monsters, "a dwell kind must leave after its stay"
    assert any("待滿" in note for note in notes), notes

    # The kinds are the table's: a fourth row added to SQL becomes a new kind.
    live = connect()
    live.execute(
        """
        UPDATE monsters SET label = '測試怪', color_r = 1, color_g = 2, color_b = 3
        WHERE id = 'inora'
        """
    )
    try:
        renamed = Monster(kind="inora")
        assert renamed.label() == "測試怪", renamed.label()
        assert renamed.color() == (1, 2, 3), renamed.color()
    finally:
        live.execute(
            """
            UPDATE monsters SET label = '伊諾拉', color_r = 70, color_g = 200,
                   color_b = 90
            WHERE id = 'inora'
            """
        )
    assert Monster(kind="inora").label() == "伊諾拉"
    print(f"monster kinds are SQL-driven OK ({len(ids)} kinds)")


def _test_stomp_food_budget() -> None:
    """The two food-starved pairs stay at their old starvation level, and no
    stomp is ever free."""
    from hakoniwa.simdb import connect, monster_stomp_effects

    # The food rows are intentionally the smallest ones: most late-game cells
    # are bare land, and the food meter is the tight one on these pairs.
    rows = {int(row["id"]): row for row in monster_stomp_effects()}
    for rid in (2, 5, 7):
        assert int(rows[rid]["amount"]) <= 3, (rid, int(rows[rid]["amount"]))
    assert int(rows[7]["amount"]) == 1, "a stomp on bare land eats the least"

    pairs = (("mil_04", "fai_03"), ("fai_01", "mil_02"))
    original = IslandState._stomp_cell
    totals = {"stomps": 0, "free": 0}

    def probe(self, i, j, monster):
        before = (self.funds, self.food, self.population)
        notes = original(self, i, j, monster)
        after = (self.funds, self.food, self.population)
        totals["stomps"] += 1
        if before == after:
            totals["free"] += 1
        return notes

    IslandState._stomp_cell = probe
    try:
        for pair in pairs:
            random.seed(0)
            state = IslandState.new_game()
            state.sim_seed = 11
            assert state.set_direction(*pair) == "ok"
            state.last_settled_at = _utc_from_epoch(1_700_000_000)
            starved = 0
            for hour in range(1, 169):
                notes = state.settle_due(1_700_000_000 + hour * SETTLE_INTERVAL_SEC)
                if any("糧食不足" in note for note in notes):
                    starved += 1
            # Before the food rows were trimmed these two pairs starved for
            # seven hours each; four is the old, accepted level.
            assert starved <= 4, (pair, starved)
            assert state.population > 0, pair
            assert state.funds >= 0 and state.food >= 0, pair
    finally:
        IslandState._stomp_cell = original
    assert totals["free"] == 0, totals
    print(
        f"stomp food budget leaves the starved pairs alone OK "
        f"({totals['stomps']} stomps, {totals['free']} free)"
    )


def _demo() -> None:
    """Print a short idle game. Same seed prints the same lines."""
    random.seed(0)
    state = IslandState.new_game()
    state.sim_seed = 4242
    state.cycle_direction("econ_01")
    state.cycle_direction("saf_01")
    print(f"sql: {SQL_REPO_PATH}")
    print(f"seed: {state.sim_seed}")
    for _ in range(8):
        notes = state.next_turn()
        for note in notes:
            if note.startswith("方向"):
                print(f"t{state.turn - 1}: {note}")
        print(
            f"  funds={state.funds} food={state.food} pop={state.population} "
            f"mil={state.military} codex={','.join(state.codex) or '-'}"
        )


if __name__ == "__main__":
    test_autonomous_turn()
    _demo()
