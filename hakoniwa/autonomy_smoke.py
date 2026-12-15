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
