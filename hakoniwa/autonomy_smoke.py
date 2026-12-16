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


def _run_hours(advisor_id: str, pair, hours: int = 168, seed: int = 11):
    """A week of idle hours with one advisor. Returns state plus every advice line."""
    random.seed(0)
    state = IslandState.new_game()
    state.sim_seed = seed
    assert state.set_direction(*pair) == "ok"
    if advisor_id:
        assert "就任" in state.appoint_advisor(advisor_id)
    origin = 1_700_000_000
    state.last_settled_at = _utc_from_epoch(origin)
    advice = []
    for hour in range(1, hours + 1):
        notes = state.settle_due(origin + hour * SETTLE_INTERVAL_SEC)
        for note in notes:
            if note.startswith("建議："):
                advice.append(note.split("：", 1)[1])
    return state, advice


def _test_advisor_pool_is_sql() -> None:
    """The advisor pool, quips, and advice lines come from the SQL file."""
    from hakoniwa.advisor import advisor_pool, effect_text
    from hakoniwa.simdb import ADVISOR_SQL_PATH, ADVISOR_SQL_REPO_PATH

    assert ADVISOR_SQL_PATH.is_file(), ADVISOR_SQL_PATH
    assert ADVISOR_SQL_REPO_PATH == "hakoniwa/sql/advisor_content.sql"
    pool = advisor_pool()
    assert 3 <= len(pool) <= 5, len(pool)
    for row in pool:
        assert str(row["quip"]), row["id"]
        assert effect_text(str(row["id"])), row["id"]
    # Every advisor has a different bonus signature, so picking one matters.
    marks = {effect_text(str(row["id"])) for row in pool}
    assert len(marks) == len(pool), marks
    con = connect()
    assert con.execute("SELECT COUNT(*) FROM advisor_advice").fetchone()[0] >= 20
    # 建議語句不是固定一句：門檻各不相同。
    thresholds = {
        (str(row["metric"]), str(row["cmp"]), int(row["threshold"]))
        for row in con.execute("SELECT metric, cmp, threshold FROM advisor_advice")
    }
    assert len(thresholds) >= 8, thresholds
    # Every placeholder a line asks for is a metric the island actually reports.
    from hakoniwa.advisor import ADVICE_METRICS, fill_text, placeholders

    for row in con.execute("SELECT id, text FROM advisor_advice"):
        for name in placeholders(str(row["text"])):
            assert name in ADVICE_METRICS, (row["id"], name)
        filled = fill_text(str(row["text"]), {name: 1 for name in ADVICE_METRICS})
        assert "{" not in filled and "}" not in filled, (row["id"], filled)
    # The advisor layer lives in its own file; the turn SQL stays untouched.
    assert "advisor" not in SQL_PATH.read_text(encoding="utf-8")


def _test_advisor_bonus_reaches_the_settlement() -> None:
    """Switching advisors changes 資金／糧食／分數 in a real week, via SQL numbers."""
    from hakoniwa.advisor import bonus_bp, bonus_deltas

    pair = ("econ_01", "saf_01")
    plain, _ = _run_hours("", pair)
    serena, _ = _run_hours("serena", pair)
    mira, _ = _run_hours("mira", pair)
    akari, _ = _run_hours("akari", pair)

    # 資金顧問 raises funds in the settled week; 農務顧問 raises food.
    assert serena.funds > plain.funds, (serena.funds, plain.funds)
    assert mira.food > plain.food, (mira.food, plain.food)
    # Each advisor only touches the stat its SQL row names (an adviser with a
    # funds row adds no food), so the pick is a real trade-off, not a free buff.
    from hakoniwa.simdb import advisor_effects

    sere = dict(advisor_effects("serena"))
    mi = dict(advisor_effects("mira"))
    assert sere.get("funds", 0) > 0 and sere.get("food", 0) == 0, sere
    assert mi.get("food", 0) > 0 and mi.get("funds", 0) == 0, mi
    funds_advisor = bonus_deltas(serena)
    food_advisor = bonus_deltas(mira)
    assert funds_advisor["funds"] > 0, funds_advisor
    assert food_advisor["food"] > 0, food_advisor
    # 分數 is a stock: the same island scores higher with the 觀光顧問 aboard.
    probe = IslandState.from_dict(plain.to_dict())
    without = probe.island_score()
    probe.appoint_advisor("akari")
    assert probe.island_score() > without, (probe.island_score(), without)
    assert bonus_bp(probe).get("score", 0) > 0

    # The numbers come from the SQL effect rows, not from the code. A fresh
    # island has no achievements, so the whole delta is the advisor's own row.
    live = connect()
    probe_adv = IslandState.new_game()
    probe_adv.appoint_advisor("serena")
    base_funds = bonus_deltas(probe_adv)["funds"]
    assert base_funds > 0, base_funds
    live.execute("UPDATE advisor_effects SET bp = bp * 2 WHERE advisor_id = 'serena'")
    try:
        doubled = bonus_deltas(probe_adv)["funds"]
        assert doubled >= base_funds * 2 - 1, (base_funds, doubled)
        assert bonus_bp(probe_adv)["funds"] == 1600
    finally:
        reset_cache()

    # The history says where the bonus came from, every hour it applies.
    assert any("顧問加成" in line and "資金" in line for line in serena.history)
    assert any("成就加成" in line for line in serena.history)


def _test_advice_follows_the_island() -> None:
    """The advice line changes with the island: at least five different lines."""
    from hakoniwa.advisor import pick_advice

    pair = ("econ_01", "saf_01")
    state, advice = _run_hours("serena", pair)
    unique = []
    for line in advice:
        if line not in unique:
            unique.append(line)
    assert len(unique) >= 5, unique
    # Each line is a real sentence with no unfilled placeholder left.
    for line in unique:
        assert "{" not in line and "}" not in line, line

    # Same island, three different states: each picks its own line. The RNG is
    # fixed so the "step down a band" variation cannot mask which band applies.
    class _TopBand:
        """A random.Random stand-in that always takes the highest band."""

        def randrange(self, n: int) -> int:
            return max(0, int(n) - 1)

    def one(**overrides):
        probe = IslandState.new_game()
        probe.sim_seed = 7
        probe.turn = 20
        probe.appoint_advisor("serena")
        for key, value in overrides.items():
            setattr(probe, key, value)
        return pick_advice(probe, _TopBand())["text"]

    empty_food = one(food=20)
    rich = one(funds=9000, food=5000)
    crowded = one(funds=10, food=5000)
    assert "糧食" in empty_food and "20" in empty_food, empty_food
    # A wealthy island is told to spend, whether by her own line or the
    # generic 資金過剩 one; a broke island is told about 資金.
    assert "資金" in rich and ("升級" in rich or "過剩" in rich), rich
    assert "資金" in crowded, crowded
    assert len({empty_food, rich, crowded}) == 3, (empty_food, rich, crowded)

    # 災害頻繁: the island remembers how often the hour brought one.
    stormy = IslandState.new_game()
    stormy.appoint_advisor("gan")
    stormy.turn = 40
    for turn in range(30, 40):
        stormy.note_disaster(turn)
    text = pick_advice(stormy, _TopBand())["text"]
    assert "災害" in text, text
    # With no recent strike the same advisor says something else.
    calm = IslandState.new_game()
    calm.appoint_advisor("gan")
    calm.turn = 40
    assert pick_advice(calm, _TopBand())["text"] != text


def _test_achievements_grow_and_unlock_buildings() -> None:
    """New SQL achievements fire in a week, add their bonus, and unlock buildings."""
    from hakoniwa.achievements import (
        earned_bonus_bp,
        label_of,
        sql_achievements,
        unlock_buildings,
    )
    from hakoniwa.model import SPAWN_ONLY_BUILDINGS, all_achievement_ids

    rows = sql_achievements()
    assert len(rows) >= 10, len(rows)
    assert all_achievement_ids() >= {str(row["id"]) for row in rows}

    pair = ("econ_01", "saf_01")
    plain, _ = _run_hours("", pair)
    state, advice = _run_hours("serena", pair)
    del advice

    new_ids = {str(row["id"]) for row in rows}
    earned = new_ids & set(state.achievements)
    assert len(earned) >= 3, sorted(earned)
    # A plain island earns them too: the conditions are island state, not the advisor.
    assert len(new_ids & set(plain.achievements)) >= 3

    # The bonus is real: at least one stat percent is on.
    bonus = earned_bonus_bp(state)
    assert bonus, state.achievements
    assert any(bp > 0 for bp in bonus.values()), bonus

    # At least one building is unlocked by an earned achievement, and it is a
    # 晚期建築 that could not be hand-placed before.
    unlocked = {kind for kind in SPAWN_ONLY_BUILDINGS if state.achievement_unlocks(kind)}
    assert unlocked, sorted(state.achievements)
    for key in state.achievements:
        for kind in unlock_buildings(key):
            assert kind in SPAWN_ONLY_BUILDINGS, (key, kind)
            assert state.achievement_unlocks(kind)

    # Before that achievement, the same building is hard-locked.
    fresh = IslandState.new_game()
    fresh.funds = 99999
    spot = next(
        (i, j)
        for i in range(fresh.size)
        for j in range(fresh.size)
        if fresh.cell(i, j).terrain == "grass" and not fresh.cell(i, j).building
    )
    for kind in sorted(unlocked):
        assert fresh.placement_hard_locked(kind), kind
        assert not fresh.can_place_building(spot[0], spot[1], kind), kind

    # On the grown island it can go down by hand, paying the SQL build cost.
    free = next(
        (i, j)
        for i in range(state.size)
        for j in range(state.size)
        if state.cell(i, j).terrain == "grass" and not state.cell(i, j).building
    )
    assert state.can_place_building(free[0], free[1], sorted(unlocked)[0])
    kind = sorted(unlocked)[0]
    before = state.funds
    assert state.place_building(free[0], free[1], kind) == "ok"
    assert state.funds < before
    assert kind in state.codex

    # The unlock is also readable in the 圖鑑 copy, from the same SQL rows.
    from hakoniwa.build_tree import unlock_met

    met, reason = unlock_met(state, kind)
    assert met is True and reason == "", (kind, met, reason)
    assert label_of(kind)


def _test_advisor_history_reconciles() -> None:
    """A week of advisor and achievement bonuses still adds up to the reels."""
    import re

    sign = {"+": 1, "-": -1, "\u2212": -1}

    def posted(text: str, word: str) -> int:
        return sum(
            sign[m.group(1)] * int(m.group(2))
            for m in re.finditer(word + r"\s*([+\-\u2212])(\d+)", text)
        )

    cash_words = (
        "資金",
        "產資",
        "秘書維護",
        "秘書政務效率",
        "觀光收入",
        "填海造陸",
        "資金超上限捨棄",
    )
    for pair in (("econ_01", "saf_01"), ("cul_01", "wel_04")):
        state, _advice = _run_hours("gan", pair)
        assert any("顧問加成" in line for line in state.history), pair
        assert any("成就加成" in line for line in state.history), pair
        food = sum(
            posted(line, "糧食") + posted(line, "產糧") for line in state.history
        )
        stub = sum(
            int(m.group(1))
            for line in state.history
            for m in re.finditer(r"人口 stub \+(\d+)", line)
        )
        starved = sum(
            int(m.group(1))
            for line in state.history
            for m in re.finditer(r"人口 −(\d+)", line)
        )
        people = sum(
            posted(line, "人口") for line in state.history if "方向：" in line
        )
        cash = 0
        for line in state.history:
            if "銀行緩衝存款" in line:
                continue
            words = (
                ("資金超上限捨棄",)
                if "資金超上限捨棄" in line
                else tuple(w for w in cash_words if w != "資金超上限捨棄")
            )
            for word in words:
                cash += posted(line, word)
        # The meters were started at the fresh island's values, so the sum of
        # the posted lines has to land exactly on them.
        start = IslandState.new_game()
        assert start.food + food == state.food, (pair, start.food + food, state.food)
        assert (
            start.population + stub - starved + people == state.population
        ), (pair, state.population)
        start_cash = start.funds + start.bank_deposit
        assert start_cash + cash == state.funds + state.bank_deposit, (
            pair,
            start_cash + cash,
            state.funds + state.bank_deposit,
        )


def _test_advisor_seniority() -> None:
    """Duty turns raise the advisor's own bonus, and switching keeps the progress."""
    from hakoniwa.advisor import bonus_bp, duty_turns, level_for_duty, level_text

    # The ladder itself is SQL: more duty, bigger scale, a cap at the top.
    from hakoniwa.simdb import advisor_levels

    rows = list(advisor_levels())
    assert len(rows) >= 3, len(rows)
    duty = [int(row["duty_turns"]) for row in rows]
    scale = [int(row["scale_bp"]) for row in rows]
    assert duty == sorted(duty) and duty[0] == 0, duty
    assert scale == sorted(scale) and scale[0] == 10000, scale
    assert scale[-1] > scale[0], scale
    assert level_for_duty(0) is not None
    assert int(level_for_duty(10**6)["level"]) == int(rows[-1]["level"])

    # A fresh advisor starts at Lv.1; a week of duty is several levels higher.
    short, _ = _run_hours("mira", ("econ_01", "saf_01"), hours=6)
    long, _ = _run_hours("mira", ("econ_01", "saf_01"), hours=168)
    assert duty_turns(short) == 6, duty_turns(short)
    assert duty_turns(long) == 168, duty_turns(long)
    assert "Lv.1" in level_text(short), level_text(short)
    assert "Lv.5" in level_text(long), level_text(long)
    # The bonus really grows with the level: same advisor, a bigger percent
    # after a week on duty.
    from hakoniwa.advisor import advisor_only_bp

    assert advisor_only_bp(long).get("food", 0) > advisor_only_bp(short).get("food", 0), (
        advisor_only_bp(short),
        advisor_only_bp(long),
    )

    # The history names the growth, so the player can see where it came from.
    assert any("顧問成長" in line for line in long.history)
    assert any("Lv.2" in line for line in long.history if "顧問成長" in line)

    # Switching away and back keeps the seniority: the level is per advisor.
    from hakoniwa.advisor import advisor_only_bp

    fresh = IslandState.new_game()
    fresh.sim_seed = 11
    assert fresh.set_direction("econ_01", "saf_01") == "ok"
    fresh.appoint_advisor("mira")
    origin = 1_700_000_000
    fresh.last_settled_at = _utc_from_epoch(origin)
    fresh.settle_due(origin + 40 * SETTLE_INTERVAL_SEC)
    assert duty_turns(fresh, "mira") == 40
    mira_before = advisor_only_bp(fresh)
    assert mira_before.get("food", 0) > 900, mira_before
    assert fresh.appoint_advisor("serena")
    assert duty_turns(fresh, "mira") == 40, duty_turns(fresh, "mira")
    assert duty_turns(fresh, "serena") == 0
    fresh.settle_due(_parse_utc_iso(fresh.last_settled_at) + 20 * SETTLE_INTERVAL_SEC)
    assert duty_turns(fresh, "serena") == 20
    assert duty_turns(fresh, "mira") == 40
    assert fresh.appoint_advisor("mira")
    assert duty_turns(fresh, "mira") == 40
    assert advisor_only_bp(fresh) == mira_before, (
        advisor_only_bp(fresh),
        mira_before,
    )
    # The page shows her level and how far the next rung is.
    from hakoniwa.advisor import next_level_text

    assert "Lv." in level_text(fresh)
    assert "小時" in next_level_text(fresh) or "最高" in next_level_text(fresh), (
        next_level_text(fresh)
    )


def _test_advisor_events() -> None:
    """Occasional SQL events show up several times a week and log their outcome."""
    from hakoniwa.advisor import apply_event, roll_event
    from hakoniwa.simdb import advisor_events

    rows = list(advisor_events())
    assert len(rows) >= 8, len(rows)
    assert any(int(row["funds"]) or int(row["food"]) for row in rows)
    assert any(str(row["advisor_id"]) for row in rows), "no advisor-specific event"
    assert any(int(row["chance_bp"]) > 0 for row in rows)

    # A week with an advisor sees several events; no advisor means none.
    state, _advice = _run_hours("gan", ("econ_01", "saf_01"))
    logged = [line for line in state.history if "顧問事件" in line]
    assert len(logged) >= 4, len(logged)
    assert len(set(state.advisor_event_log)) >= 2, state.advisor_event_log
    # Every event line is kept in 歷史記錄 and names its own title.
    titles = {str(row["title"]) for row in rows}
    for line in logged:
        assert any(title in line for title in titles), line

    quiet, _advice = _run_hours("", ("econ_01", "saf_01"))
    assert not [line for line in quiet.history if "顧問事件" in line]

    # The event RNG is the per-hour one: the same island rolls the same event.
    probe = IslandState.new_game()
    probe.sim_seed = 11
    probe.turn = 40
    probe.appoint_advisor("gan")
    first = roll_event(probe)
    again = roll_event(IslandState.from_dict(probe.to_dict()))
    assert (first or {}).get("id") == (again or {}).get("id")

    # An event's own numbers reach the meters and the line states them.
    before_funds = probe.funds
    line = apply_event(probe, {"id": 1, "title": "提案", "text": "測試", "funds": 3, "food": 0, "score": 0})
    assert probe.funds == before_funds + 3, (before_funds, probe.funds)
    assert "資金 +3" in line, line
    assert "顧問事件" in line


def _test_advisor_and_achievements() -> None:
    from hakoniwa.achievements import earned_bonus_bp
    from hakoniwa.advisor import bonus_bp

    _test_advisor_pool_is_sql()
    _test_advisor_bonus_reaches_the_settlement()
    _test_advice_follows_the_island()
    _test_achievements_grow_and_unlock_buildings()
    _test_advisor_history_reconciles()
    _test_advisor_seniority()
    _test_advisor_events()

    # A save keeps the advisor, her advice, and the achievements.
    pair = ("econ_01", "saf_01")
    state, _advice = _run_hours("mira", pair, hours=24)
    blob = state.to_dict()
    assert blob["advisor"] == "mira"
    assert blob["advisor_advice_text"]
    assert blob["disaster_turns"]
    loaded = IslandState.from_dict(blob)
    assert loaded.advisor_id == "mira"
    assert loaded.advisor_advice_text == state.advisor_advice_text
    assert loaded.achievements == state.achievements
    assert bonus_bp(loaded) == bonus_bp(state)
    assert earned_bonus_bp(loaded) == earned_bonus_bp(state)
    assert loaded.island_score() == state.island_score()
    # Old saves without any advisor key still load, with no advisor and no bonus.
    bare = state.to_dict()
    for key in ("advisor", "advisor_advice_key", "advisor_advice_text", "disaster_turns"):
        bare.pop(key, None)
    legacy = IslandState.from_dict(bare)
    assert legacy.advisor_id == ""
    assert bonus_bp(legacy).get("funds", 0) == earned_bonus_bp(legacy).get("funds", 0)
    print("advisor and achievements OK")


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
    _test_advisor_and_achievements()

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
    print("advisor:", state.appoint_advisor("serena"))
    for _ in range(8):
        notes = state.next_turn()
        for note in notes:
            if note.startswith("方向") or note.startswith("建議"):
                print(f"t{state.turn - 1}: {note}")
        print(
            f"  funds={state.funds} food={state.food} pop={state.population} "
            f"mil={state.military} codex={','.join(state.codex) or '-'}"
        )
    print("achievements:", "、".join(state.achievements))


if __name__ == "__main__":
    test_autonomous_turn()
    _demo()
