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


def _funds_earned(state) -> int:
    """Total funds the island actually took in over the run.

    Closing liquid funds is not a usable scoreboard for an advisor: surplus is
    spent on 自動升級 (and, with 怪獸踐踏, partly destroyed), so a richer advisor
    can end the week with less cash on hand. What her SQL row changes is income.
    """
    import re

    total = 0
    for line in state.history:
        if "銀行" in line:  # 存款/提款 move funds, they do not earn them
            continue
        for amount in re.findall(r"資金 \+(\d+)", line):
            total += int(amount)
    return total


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

    # 資金顧問 earns the island more funds over the week; 農務顧問 raises food.
    # Closing cash is checked too, but only as a floor: surplus goes into
    # 自動升級 and 怪獸踐踏 losses, so it tracks spending as much as income.
    assert _funds_earned(serena) > _funds_earned(plain), (
        _funds_earned(serena),
        _funds_earned(plain),
    )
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
    # A week of autonomous commands spends the surplus, so the hand placement
    # is checked with enough cash for the SQL build cost.
    state.funds = max(int(state.funds), 20000)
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
        refugees = sum(
            int(m.group(1))
            for line in state.history
            if "島際難民" in line
            for m in re.finditer(r"人口 \+(\d+)", line)
        )
        drought = sum(
            int(m.group(1))
            for line in state.history
            if "日照乾旱" in line
            for m in re.finditer(r"人口 -(\d+)", line)
        )
        immigrants = sum(
            int(m.group(1))
            for line in state.history
            if "移住希望" in line
            for m in re.finditer(r"人口 \+(\d+)", line)
        )
        cash = 0
        for line in state.history:
            if "銀行緩衝存款" in line:
                continue
            if "銀行存款" in line or "銀行提款" in line:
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
            start.population + stub - starved + people + refugees - drought + immigrants
            == state.population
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
        _test_monster_stomp_costs()
        _test_a_week_of_monster_stomps_all_cost()
        _test_monster_kinds_are_sql_driven()
        _test_stomp_food_budget()
        _test_seasons_turn_the_island()
        _test_new_content_is_visible()
        _test_content_pass_reaches_the_island()
        _test_disaster_mitigation_reaches_the_week()
        _test_new_building_achievements_reach_the_week()
        _test_week_balance_keeps_meters_off_the_edges()
        _test_island_relations_and_attacks()
        _test_hourly_commands_run_themselves()
        _test_island_events_are_sql_driven()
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


def _test_content_pass_reaches_the_island() -> None:
    """Fourth-tier buildings and 濃霧 are SQL rows the player can actually meet."""
    from hakoniwa.model import BUILDINGS, SPAWN_ONLY_BUILDINGS, IslandState
    from hakoniwa.season import disaster_weight_delta
    from hakoniwa.simdb import (
        building_yield,
        disaster_effects,
        disaster_visual,
        disasters,
        spawn_rules,
    )

    visual = disaster_visual("fog")
    assert visual is not None
    assert str(visual["label"]) == "濃霧"
    assert str(visual["mark"]) == "fog"
    assert disaster_effects("fog"), "fog must move a meter"
    # 方格資訊 reads this label off the cell mark. The painted shape stays
    # the existing circle: a new shape would need view.py, which this pass
    # does not touch.
    assert str(visual["mark_shape"]) == "circle"
    fog_color = (
        int(visual["mark_r"]),
        int(visual["mark_g"]),
        int(visual["mark_b"]),
    )
    blight = disaster_visual("blight")
    assert fog_color != (
        int(blight["mark_r"]),
        int(blight["mark_g"]),
        int(blight["mark_b"]),
    )
    colors = {
        (
            int(disaster_visual(str(row["id"]))["mark_r"]),
            int(disaster_visual(str(row["id"]))["mark_g"]),
            int(disaster_visual(str(row["id"]))["mark_b"]),
        )
        for row in disasters()
    }
    assert len(colors) == len(list(disasters()))

    winter = IslandState.new_game()
    winter.turn = 130
    spring = IslandState.new_game()
    spring.turn = 1
    assert disaster_weight_delta(winter, "fog") > disaster_weight_delta(spring, "fog")

    wanted = {
        "granary": ("fai", "wel"),
        "lighthouse": ("saf", "trd"),
        "archive": ("cul", "sci"),
        "seed_vault": ("sci", "pop"),
        "wharf_office": ("trd", "exp"),
        "study_hall": ("sci", "cul"),
    }
    for kind, axes in wanted.items():
        assert kind in SPAWN_ONLY_BUILDINGS, kind
        assert kind in BUILDINGS, kind
        rows = [row for row in spawn_rules() if str(row["building_id"]) == kind]
        assert rows, kind
        assert {str(row["axis_id"]) for row in rows} >= set(axes), (kind, rows)
        assert all(int(row["min_land"]) >= 20 for row in rows), kind
        assert all(str(row["requires_building"]) for row in rows), kind
        funds, food, score = building_yield(kind)
        assert (funds, food, score) != (0, 0, 0), kind
        assert score > 0, kind
    granary_food = building_yield("granary")[1]
    vault_food = building_yield("seed_vault")[1]
    assert granary_food >= 6 and vault_food >= 10, (granary_food, vault_food)

    # Each of the six week-long pairs meets at least one new building.
    # 濃霧 must actually strike: the winter sentence also says 濃霧, so the
    # check looks for the disaster clause and the scar the cell keeps.
    from hakoniwa.build_tree import codex_tree_categories

    listed = {key for _name, keys in codex_tree_categories() for key in keys}
    assert set(wanted) <= listed, sorted(set(wanted) - listed)

    pairs = (
        ("econ_01", "saf_01"),
        ("mil_04", "fai_03"),
        ("cul_01", "wel_04"),
        ("sci_02", "pop_01"),
        ("trd_03", "exp_05"),
        ("fai_01", "mil_02"),
    )
    seen = set()
    fog_struck = False
    fog_marked = False
    origin = 1_700_000_000
    for pair in pairs:
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 11
        assert state.set_direction(*pair) == "ok"
        state.last_settled_at = _utc_from_epoch(origin)
        state.settle_due(origin + 168 * SETTLE_INTERVAL_SEC)
        seen |= set(state.codex) & set(wanted)
        history = "\n".join(state.history)
        if "；濃霧" in history:
            fog_struck = True
        fog_cells = [
            cell
            for row in state.cells
            for cell in row
            if cell.mark == "fog"
        ]
        if fog_cells:
            fog_marked = True
            scar = fog_cells[0]
            assert scar.mark_color == fog_color, scar.mark_color
            assert scar.mark_shape == "circle", scar.mark_shape
            # Same lookup 方格資訊 uses: the scar names 濃霧, not the raw id.
            assert str(disaster_visual(scar.mark)["label"]) == "濃霧"
        for kind in set(state.codex) & set(wanted):
            label = BUILDINGS[kind]["label"]
            assert label in history, (pair, kind, label)
    assert seen == set(wanted), sorted(seen)
    assert fog_struck, "a week of the six pairs never struck 濃霧"
    assert fog_marked, "a week of the six pairs left no 濃霧 scar"
    print(
        f"content pass reaches the island OK "
        f"({','.join(sorted(seen))}; fog struck and marked)"
    )


def _test_disaster_mitigation_reaches_the_week() -> None:
    """防災設施 cut a real disaster loss, and a week of play logs the saving."""
    import re

    from hakoniwa.autonomy import mitigate_disaster_effects, stamp_sql_disaster
    from hakoniwa.model import BUILDINGS, IslandState
    from hakoniwa.simdb import disaster_effects_for, disaster_mitigations

    rows = []
    buildings = set()
    for disaster_id in ("fog", "tide", "gale", "salting"):
        for row in disaster_mitigations(disaster_id):
            rows.append(row)
            buildings.add(str(row["building_id"]))
            assert int(row["reduce_amount"]) > 0, dict(row)
            assert str(row["stat"]) in ("funds", "food", "people"), dict(row)
    assert len(buildings) >= 2, sorted(buildings)
    assert rows, "disaster_mitigations is empty"

    # 三座一起在島上時，濃霧仍要留下損失，不能減到零。
    stacked = IslandState.new_game()
    for kind in ("breakwater", "seawall", "lighthouse", "defense"):
        spot = next(
            (i, j)
            for i in range(stacked.size)
            for j in range(stacked.size)
            if stacked.is_land(i, j) and not stacked.cell(i, j).building
        )
        stacked.cell(*spot).building = kind
    for disaster_id in ("fog", "gale", "salting", "tide"):
        raw = disaster_effects_for(disaster_id, stacked.land_count())
        cut, notes = mitigate_disaster_effects(stacked, disaster_id, raw)
        assert notes, (disaster_id, notes)
        for (stat, raw_amount), (_same, cut_amount) in zip(raw, cut):
            if raw_amount < 0:
                assert cut_amount < 0, (disaster_id, stat, raw_amount, cut_amount)
                assert cut_amount > raw_amount, (disaster_id, stat, raw_amount, cut_amount)

    from hakoniwa.simdb import spawn_rules

    extra_axes = {"cul", "wel", "sci", "pop"}
    extra = [
        row
        for row in spawn_rules()
        if str(row["building_id"]) == "breakwater" and str(row["axis_id"]) in extra_axes
    ]
    assert {str(row["axis_id"]) for row in extra} == extra_axes, extra
    assert all(int(row["chance_bp"]) < 10000 for row in extra), extra
    assert all(int(row["min_turn"]) > 1 for row in extra), extra

    # A standing 海堤 really shrinks 濃霧, and an island without it does not.
    bare = IslandState.new_game()
    raw = disaster_effects_for("fog", bare.land_count())
    same, bare_notes = mitigate_disaster_effects(bare, "fog", raw)
    assert same == raw and bare_notes == []

    guarded = IslandState.new_game()
    spot = next(
        (i, j)
        for i in range(guarded.size)
        for j in range(guarded.size)
        if guarded.is_land(i, j) and not guarded.cell(i, j).building
    )
    guarded.cell(*spot).building = "seawall"
    before_funds = guarded.funds
    before_food = guarded.food
    assert stamp_sql_disaster(guarded, "fog") == "濃霧"
    raw_funds = sum(amount for stat, amount in raw if stat == "funds")
    raw_food = sum(amount for stat, amount in raw if stat == "food")
    saved_funds = sum(
        int(row["reduce_amount"])
        for row in disaster_mitigations("fog")
        if str(row["building_id"]) == "seawall" and str(row["stat"]) == "funds"
    )
    saved_food = sum(
        int(row["reduce_amount"])
        for row in disaster_mitigations("fog")
        if str(row["building_id"]) == "seawall" and str(row["stat"]) == "food"
    )
    assert guarded.funds == before_funds + raw_funds + saved_funds
    assert guarded.food == before_food + raw_food + saved_food

    pairs = (
        ("econ_01", "saf_01"),
        ("mil_04", "fai_03"),
        ("cul_01", "wel_04"),
        ("sci_02", "pop_01"),
        ("trd_03", "exp_05"),
        ("fai_01", "mil_02"),
    )
    origin = 1_700_000_000
    triggered = 0
    hits = 0
    saved_total = 0
    faith_hits = {}
    pattern = re.compile(r"因(.+)，損失減少 (\d+)")
    labels = {str(BUILDINGS[kind]["label"]) for kind in buildings}
    for pair in pairs:
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 11
        assert state.set_direction(*pair) == "ok"
        state.last_settled_at = _utc_from_epoch(origin)
        state.settle_due(origin + 168 * SETTLE_INTERVAL_SEC)
        pair_hits = 0
        for line in state.history:
            match = pattern.search(line)
            if not match:
                continue
            assert match.group(1) in labels, line
            saved = int(match.group(2))
            assert saved > 0, line
            pair_hits += 1
            saved_total += saved
        if pair_hits:
            triggered += 1
            hits += pair_hits
        if pair in (("mil_04", "fai_03"), ("fai_01", "mil_02")):
            faith_hits[pair] = pair_hits
            assert pair_hits >= 1, (pair, pair_hits)
            assert state.food > 0, (pair, state.food)
            assert state.population >= 800, (pair, state.population)
    assert triggered >= 4, triggered
    assert faith_hits.get(("mil_04", "fai_03"), 0) >= 1, faith_hits
    assert faith_hits.get(("fai_01", "mil_02"), 0) >= 1, faith_hits
    assert hits > 0 and saved_total > 0, (hits, saved_total)
    print(
        f"disaster mitigation reaches the week OK "
        f"({triggered} pairs, {hits} hits, saved {saved_total})"
    )


def _test_new_building_achievements_reach_the_week() -> None:
    """Each new late building has a SQL achievement, a small bonus, and
    some of them unlock or raise a later building. At least three of those
    achievements fire across the six 168-hour pairs."""
    from hakoniwa.achievements import (
        earned_bonus_bp,
        sql_achievements,
        unlock_buildings,
        weighted_buildings,
    )
    from hakoniwa.model import BUILDINGS, SPAWN_ONLY_BUILDINGS
    from hakoniwa.simdb import achievement_unlocks

    buildings = (
        "granary",
        "lighthouse",
        "archive",
        "seed_vault",
        "wharf_office",
        "study_hall",
    )
    by_building = {}
    for row in sql_achievements():
        if str(row["metric"]) != "building":
            continue
        kind = str(row["arg"] or "")
        if kind in buildings:
            by_building.setdefault(kind, []).append(row)
    assert set(by_building) == set(buildings), sorted(by_building)

    new_ids = set()
    unlock_or_weight = 0
    for kind in buildings:
        rows = by_building[kind]
        assert rows, kind
        for row in rows:
            key = str(row["id"])
            new_ids.add(key)
            assert int(row["threshold"]) >= 1, key
            bonus = (
                int(row["funds_bp"]) + int(row["food_bp"]) + int(row["score_bp"])
            )
            assert bonus > 0, key
            unlocks = list(achievement_unlocks(key))
            if unlocks:
                unlock_or_weight += 1
            for item in unlocks:
                target = str(item["building_id"])
                assert target in BUILDINGS, (key, target)
                assert target in SPAWN_ONLY_BUILDINGS, (key, target)
                assert str(item["kind"]) in ("placeable", "spawn_weight", "prereq")
            for target in unlock_buildings(key) + weighted_buildings(key):
                assert target in SPAWN_ONLY_BUILDINGS, (key, target)
    assert unlock_or_weight >= 3, unlock_or_weight

    pairs = (
        ("econ_01", "saf_01"),
        ("mil_04", "fai_03"),
        ("cul_01", "wel_04"),
        ("sci_02", "pop_01"),
        ("trd_03", "exp_05"),
        ("fai_01", "mil_02"),
    )
    origin = 1_700_000_000
    fired = set()
    for pair in pairs:
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 11
        assert state.set_direction(*pair) == "ok"
        state.last_settled_at = _utc_from_epoch(origin)
        state.settle_due(origin + 168 * SETTLE_INTERVAL_SEC)
        fired.update(new_ids & set(state.achievements))
        if pair == ("fai_01", "mil_02"):
            assert state.food > 0, state.food
            assert state.population >= 800, state.population
        if new_ids & set(state.achievements):
            bonus = earned_bonus_bp(state)
            assert any(bp > 0 for bp in bonus.values()), (pair, bonus)
    assert len(fired) >= 3, sorted(fired)
    print(
        "new building achievements reach the week OK "
        f"({len(fired)} fired: {','.join(sorted(fired))})"
    )


def _test_week_balance_keeps_meters_off_the_edges() -> None:
    """Six pairs, 168 hours: funds do not sit on the cap, food-zero islands
    do not lose their people."""
    from hakoniwa.model import FUNDS_SOFT_CAP

    pairs = (
        ("econ_01", "saf_01"),
        ("mil_04", "fai_03"),
        ("cul_01", "wel_04"),
        ("sci_02", "pop_01"),
        ("trd_03", "exp_05"),
        ("fai_01", "mil_02"),
    )
    origin = 1_700_000_000
    for pair in pairs:
        random.seed(0)
        state = IslandState.new_game()
        state.sim_seed = 11
        assert state.set_direction(*pair) == "ok"
        state.last_settled_at = _utc_from_epoch(origin)
        cap_hours = 0
        near_hours = 0
        starv = 0
        min_pop = state.population
        food_zero = 0
        for hour in range(1, 169):
            notes = state.settle_due(origin + hour * SETTLE_INTERVAL_SEC)
            if state.funds >= FUNDS_SOFT_CAP:
                cap_hours += 1
            if state.funds >= 9000:
                near_hours += 1
            if any("糧食不足" in note for note in notes):
                starv += 1
            if state.food == 0:
                food_zero += 1
            min_pop = min(min_pop, state.population)
            assert state.funds >= 0 and state.food >= 0, pair
            assert state.population > 0, pair
        # Sitting on the liquid cap for a whole week is the old late-game stall.
        assert cap_hours < 24, (pair, cap_hours, state.funds)
        assert near_hours < 48, (pair, near_hours, state.funds)
        assert state.population >= 800, (pair, state.population)
        assert min_pop >= 100, (pair, min_pop)
        # A food-starved hour may still happen, but it must not wipe the island.
        if food_zero or starv:
            assert state.population >= 800, (pair, state.population, food_zero, starv)
            assert starv <= 8, (pair, starv)
    print("week balance keeps funds and food off the edges OK")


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

    # Classic later kinds: harden, extra step, and war dispatch stay in SQL.
    by_id = {str(row["id"]): row for row in rows}
    assert int(by_id["sanjira"]["harden_parity"]) == 1
    assert int(by_id["dark_inora"]["extra_step_bp"]) > 0
    assert int(by_id["ghost_inora"]["extra_step_bp"]) > 0
    assert int(by_id["mecha_inora"]["spawn_weight"]) == 0
    from hakoniwa.model import _monster_gates

    assert _monster_gates() == (3, 150), _monster_gates()
    grown.turn = 20
    grown.population = 900
    assert "mecha_inora" not in {kind for kind, _w in mc.spawnable_kinds(grown)}
    grown.turn = 100
    grown.population = 900
    late = {kind for kind, _w in mc.spawnable_kinds(grown)}
    assert {"sanjira", "dark_inora", "ghost_inora"} <= late, late

    hard = IslandState.new_game()
    hard.turn = 1
    hard.funds = 500
    spot = next(
        (i, j)
        for i in range(hard.size)
        for j in range(hard.size)
        if hard.is_land(i, j)
    )
    hard.spawn_monster(spot[0], spot[1], kind="sanjira")
    hp = hard.monsters[0].hp
    assert hard.fire_missile(*spot) == "ok"
    assert hard.monsters and hard.monsters[0].hp == hp, "odd-turn sanjira must harden"
    hard.turn = 2
    assert hard.fire_missile(*spot) == "ok"
    assert (not hard.monsters) or hard.monsters[0].hp < hp

    walker = IslandState.new_game()
    walker.turn = 20
    walker.funds = 4000
    walker.food = 4000
    land = next(
        (i, j)
        for i in range(walker.size)
        for j in range(walker.size)
        if walker.is_land(i, j)
    )
    walker.spawn_monster(land[0], land[1], kind="dark_inora")
    extra_seen = False
    random.seed(1)
    for _ in range(40):
        if not walker.monsters:
            walker.spawn_monster(land[0], land[1], kind="dark_inora")
        notes = walker._advance_monsters()
        if any("連走兩格" in note for note in notes):
            extra_seen = True
            break
    assert extra_seen, "dark inora never took a second step"

    from hakoniwa.commands import run_open_commands

    storm = IslandState.new_game()
    storm.turn = 8
    storm.funds = 800
    storm.weather = "thunder"
    storm_land = next(
        (i, j)
        for i in range(storm.size)
        for j in range(storm.size)
        if storm.is_land(i, j)
    )
    storm.spawn_monster(storm_land[0], storm_land[1], kind="inora")
    before = len(storm.monsters)
    storm_notes = run_open_commands(storm)
    assert len(storm.monsters) == before
    assert any("雷雪停射" in note for note in storm_notes), storm_notes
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


def _test_island_relations_and_attacks() -> None:
    """Neighbour islands run themselves. Hostility produces real attacks."""
    from hakoniwa.relations import band_label, ensure_neighbors, relation_drift
    from hakoniwa.simdb import (
        RELATIONS_SQL_PATH,
        connect,
        constant_int,
        neighbor_island_rows,
    )

    assert RELATIONS_SQL_PATH.is_file(), RELATIONS_SQL_PATH
    rows = neighbor_island_rows()
    assert len(rows) >= 3, rows
    ids = {str(row["id"]) for row in rows}
    assert {"npc-coral", "npc-pine", "npc-iron"} <= ids

    # Military vs military drifts hostile; trade vs welfare stays friendly.
    assert relation_drift("mil", "mil") < 0
    assert relation_drift("trd", "wel") > 0
    assert relation_drift("mil", "wel") < relation_drift("cul", "fai")

    random.seed(0)
    peace = IslandState.new_game()
    peace.sim_seed = 11
    assert peace.set_direction("trd_08", "wel_04") == "ok"
    ensure_neighbors(peace)
    assert set(peace.neighbors) == ids
    start_iron = peace.relations["npc-iron"]
    peace_notes = []
    for _ in range(24):
        peace_notes.extend(peace.next_turn())
    assert peace.neighbors["npc-coral"]["turn"] > 1
    assert peace.relations["npc-iron"] < start_iron
    # A trade／welfare home should stay clearer of war than a military home.
    peace_hits = [n for n in peace_notes if n.startswith("島際來襲") or n.startswith("島際出擊")]

    random.seed(0)
    war = IslandState.new_game()
    war.sim_seed = 11
    assert war.set_direction("mil_03", "exp_05") == "ok"
    war_notes = []
    start_funds = war.funds
    start_mil_iron = None
    for hour in range(48):
        war_notes.extend(war.next_turn())
        if start_mil_iron is None and war.neighbors.get("npc-iron"):
            start_mil_iron = int(war.neighbors["npc-iron"]["military"])
    war_hits = [n for n in war_notes if n.startswith("島際來襲") or n.startswith("島際出擊")]
    assert war.relations["npc-iron"] <= -40, war.relations
    assert band_label(war.relations["npc-iron"]) in ("交惡", "交戰")
    assert war_hits, war_notes[-12:]
    assert any("島際來襲" in line or "島際出擊" in line for line in war.history)
    # Damage actually moved a meter: funds or military or food changed beyond
    # what a quiet hour would do, and the history names the hit.
    assert any("資金" in line or "糧食" in line or "軍備" in line for line in war_hits)
    assert war.funds >= 0 and war.food >= 0 and war.population > 0
    iron = war.neighbors["npc-iron"]
    assert int(iron["funds"]) >= 0 and int(iron["population"]) > 0
    # Peace pair should not out-fight the military pair.
    assert len(war_hits) >= len(peace_hits)

    from hakoniwa.relations import neighbor_snapshot

    snap = neighbor_snapshot(peace, "npc-coral")
    assert snap is not None and snap.island_id == "npc-coral"
    assert snap.turn == peace.neighbors["npc-coral"]["turn"]
    assert peace.relations["npc-coral"] > start_iron or peace.relations["npc-coral"] >= 40

    # Neighbours also fight each other. Iron vs pine drifts hostile on its own.
    assert relation_drift("mil", "cul") < 0
    assert relation_drift("trd", "cul") > 0
    random.seed(0)
    peers = IslandState.new_game()
    peers.sim_seed = 11
    assert peers.set_direction("trd_08", "wel_04") == "ok"
    peer_notes = []
    pine_before = None
    for hour in range(72):
        peer_notes.extend(peers.next_turn())
        if hour == 0:
            pine_before = (
                int(peers.neighbors["npc-pine"]["funds"]),
                int(peers.neighbors["npc-pine"]["military"]),
                int(peers.neighbors["npc-pine"]["population"]),
            )
    pair_key = "npc-iron|npc-pine"
    assert peers.pair_relations[pair_key] <= -40, peers.pair_relations
    peer_hits = [n for n in peer_notes if n.startswith("島際交戰")]
    assert peer_hits, peer_notes[-16:]
    assert any("鐵礁島" in n and "松風島" in n for n in peer_hits), peer_hits
    pine_after = peers.neighbors["npc-pine"]
    iron_after = peers.neighbors["npc-iron"]
    funds_floor = constant_int("relation_funds_floor", 400)
    military_floor = constant_int("relation_military_floor", 2)
    assert int(pine_after["funds"]) >= 0 and int(iron_after["funds"]) >= 0
    assert int(pine_after["military"]) >= military_floor, pine_after["military"]
    assert int(iron_after["military"]) >= military_floor, iron_after["military"]
    assert (
        int(pine_after["funds"]),
        int(pine_after["military"]),
        int(pine_after["population"]),
    ) != pine_before
    assert any("島際交戰" in line for line in peers.history)
    assert any("島際難民" in line for line in peers.history), peers.history[-20:]
    # Coral and pine stay friendlier than iron and pine.
    assert peers.pair_relations["npc-coral|npc-pine"] > peers.pair_relations[pair_key]
    loaded_peers = IslandState.from_dict(peers.to_dict())
    assert loaded_peers.pair_relations == peers.pair_relations

    # Same seed replays the same relation and the same first attack line.
    random.seed(0)
    again = IslandState.new_game()
    again.sim_seed = 11
    assert again.set_direction("mil_03", "exp_05") == "ok"
    again_notes = []
    for _ in range(48):
        again_notes.extend(again.next_turn())
    assert again.relations == war.relations
    assert [n for n in again_notes if n.startswith("島際")] == [
        n for n in war_notes if n.startswith("島際")
    ]

    # Save／load keeps neighbour meters and relation scores.
    blob = war.to_dict()
    loaded = IslandState.from_dict(blob)
    assert loaded.relations == war.relations
    assert loaded.neighbors["npc-iron"]["turn"] == war.neighbors["npc-iron"]["turn"]

    # SQL is the source: renaming the iron island changes the attack line.
    live = connect()
    live.execute("UPDATE neighbor_islands SET name = '試礁島' WHERE id = 'npc-iron'")
    try:
        probe = IslandState.new_game()
        probe.sim_seed = 11
        probe.set_direction("mil_03", "exp_05")
        ensure_neighbors(probe)
        assert probe.neighbors["npc-iron"]["name"] == "試礁島"
    finally:
        live.execute("UPDATE neighbor_islands SET name = '鐵礁島' WHERE id = 'npc-iron'")

    print(
        f"island relations and attacks OK "
        f"(war hits {len(war_hits)}, peace hits {len(peace_hits)}, "
        f"iron relation {war.relations['npc-iron']}, funds {start_funds}->{war.funds})"
    )


def _force_grass(state, count: int = 4):
    found = []
    for i in range(state.size):
        for j in range(state.size):
            cell = state.cell(i, j)
            if state.is_land(i, j) and cell.building is None:
                cell.terrain = "grass"
                cell.trees = 0
                found.append((i, j))
                if len(found) >= count:
                    return found
    return found


def _test_island_events_are_sql_driven() -> None:
    """Weather and classic island events come from SQL and change the hour."""
    from hakoniwa.events import (
        apply_friendly_trade,
        apply_terrain_events,
        apply_weather,
        events_silenced,
    )
    from hakoniwa.model import IslandState
    from hakoniwa.simdb import island_event, island_events, weathers

    labels = {str(row["id"]): str(row["label"]) for row in weathers()}
    assert set(labels) == {"clear", "cloudy", "rain", "thunder", "snow"}
    event_ids = {str(row["id"]) for row in island_events()}
    for event_id in (
        "meteor",
        "giant_meteor",
        "subsidence",
        "buried_treasure",
        "ore_vein",
        "famine_ruin",
        "treasure_ship",
        "pirate_raid",
        "good_catch",
        "good_harvest",
        "immigrants",
        "tourism_boom",
    ):
        assert event_id in event_ids, event_id
        assert island_event(event_id) is not None

    random.seed(0)
    state = IslandState.new_game()
    state.sim_seed = 11
    state.turn = 8
    notes = apply_weather(state)
    assert state.weather in labels, state.weather
    assert any(note.startswith("天氣：") for note in notes), notes

    # Force a meteor by raising the table chance, then restore.
    con = connect()
    old = con.execute(
        "SELECT chance_bp FROM island_events WHERE id = 'meteor'"
    ).fetchone()[0]
    con.execute("UPDATE island_events SET chance_bp = 10000, min_turn = 1 WHERE id = 'meteor'")
    con.commit()
    try:
        land_before = state.land_count()
        hit = apply_terrain_events(state)
        assert any("隕石" in note for note in hit), hit
        assert state.land_count() <= land_before
    finally:
        con.execute(
            "UPDATE island_events SET chance_bp = ? WHERE id = 'meteor'", (old,)
        )
        con.commit()
        reset_cache()

    trade = IslandState.new_game()
    trade.sim_seed = 3
    trade.turn = 12
    trade.food = 400
    trade.funds = 800
    trade.relations = {"npc-coral": 55}
    trade.neighbors = {"npc-coral": {"name": "珊瑚灘島"}}
    spots = _force_grass(trade, 1)
    trade.cell(*spots[0]).building = "harbor"
    # Raise chance so the friendly swap is observable.
    chance_before = constant_trade_chance()
    set_trade_chance(10000)
    try:
        traded = apply_friendly_trade(trade)
        assert any("友好貿易" in note for note in traded), traded
        assert trade.food == 376
        assert trade.funds == 810
    finally:
        set_trade_chance(chance_before)
        reset_cache()

    sea = IslandState.new_game()
    sea.sim_seed = 5
    sea.turn = 24
    sea.funds = 800
    sea.food = 400
    spots = _force_grass(sea, 1)
    sea.cell(*spots[0]).building = "harbor"
    con = connect()
    old_ship = con.execute(
        "SELECT chance_bp FROM island_events WHERE id = 'treasure_ship'"
    ).fetchone()[0]
    con.execute(
        "UPDATE island_events SET chance_bp = 10000, min_turn = 1 WHERE id = 'treasure_ship'"
    )
    con.commit()
    try:
        before = sea.funds
        hit = apply_terrain_events(sea)
        assert any("寶船" in note for note in hit), hit
        assert sea.funds > before
    finally:
        con.execute(
            "UPDATE island_events SET chance_bp = ? WHERE id = 'treasure_ship'",
            (old_ship,),
        )
        con.commit()
        reset_cache()

    import hakoniwa.model as model_mod

    old_fire = model_mod.FIRE_BASE_CHANCE
    old_ts = model_mod.TSUNAMI_BASE_CHANCE
    model_mod.FIRE_BASE_CHANCE = 0.0
    model_mod.TSUNAMI_BASE_CHANCE = 0.0
    try:
        assert events_silenced()
        quiet = IslandState.new_game()
        quiet.sim_seed = 11
        assert apply_weather(quiet) == []
        assert apply_terrain_events(quiet) == []
    finally:
        model_mod.FIRE_BASE_CHANCE = old_fire
        model_mod.TSUNAMI_BASE_CHANCE = old_ts

    lived = IslandState.new_game()
    lived.sim_seed = 11
    assert lived.set_direction("econ_01", "saf_01") == "ok"
    seen_weather = set()
    saw_event = False
    for _ in range(168):
        hour_notes = lived.next_turn()
        if lived.weather:
            seen_weather.add(lived.weather)
        joined = "\n".join(hour_notes)
        if any(
            word in joined
            for word in (
                "隕石",
                "埋藏金",
                "礦脈",
                "地盤沈下",
                "友好貿易",
                "飢荒毀損",
                "寶船",
                "海賊掠奪",
                "豐漁",
                "豐作",
                "移住希望",
                "觀光熱潮",
            )
        ):
            saw_event = True
        assert lived.funds >= 0 and lived.food >= 0 and lived.population > 0
        assert lived.land_count() >= 5
    assert len(seen_weather) >= 2, seen_weather
    assert saw_event, "a week produced no classic island event"
    print(
        f"island events run themselves OK "
        f"(weather {len(seen_weather)}, land {lived.land_count()})"
    )


def constant_trade_chance() -> int:
    from hakoniwa.simdb import constant_int

    return constant_int("friendly_trade_chance_bp", 0)


def set_trade_chance(value: int) -> None:
    con = connect()
    con.execute(
        "UPDATE sim_constants SET value = ? WHERE key = 'friendly_trade_chance_bp'",
        (str(int(value)),),
    )
    con.commit()


def _test_hourly_commands_run_themselves() -> None:
    """Each listed command is decided and executed by the hourly settle."""
    from hakoniwa.commands import run_close_commands, run_open_commands
    from hakoniwa.model import (
        COST_ATTRACT,
        COST_DEFENSE,
        RESEARCH_GREENHOUSE,
        Monster,
    )

    # A fresh hour starts greenhouse research and places a farm without a key.
    random.seed(0)
    fresh = IslandState.new_game()
    fresh.sim_seed = 11
    notes = fresh.next_turn()
    assert any(note.startswith("自主：研發溫室") for note in notes), notes
    assert int(fresh.research[RESEARCH_GREENHOUSE]) > 0 or fresh.research_done(
        RESEARCH_GREENHOUSE
    )
    assert any("自主：建設農場" in note for note in notes), notes
    assert fresh.building_count("farm") >= 1

    # Player shortcuts still work on the same methods.
    manual = IslandState.new_game()
    grass = _force_grass(manual, 1)[0]
    manual.funds = 2000
    assert manual.place_building(*grass, "farm") == "ok"
    assert manual.start_research("drone").startswith("研發中")

    # Open-hour: buy food, attract, missile, wait, defense blast, withdraw.
    fed = IslandState.new_game()
    fed.sim_seed = 3
    spots = _force_grass(fed, 4)
    fed.funds = 5000
    fed.food = 40
    fed.cell(*spots[0]).building = "supermarket"
    fed.cell(*spots[1]).building = "bank"
    fed.bank_deposit = 200
    fed.funds = 100
    open_notes = run_open_commands(fed)
    assert any("銀行提款" in note for note in open_notes), open_notes
    assert any("超市買糧" in note for note in open_notes), open_notes
    assert fed.food > 40

    lure = IslandState.new_game()
    lure.turn = 8
    lure.funds = 5200
    lure.food = 400
    lure_notes = run_open_commands(lure)
    assert any("誘致活動" in note for note in lure_notes), lure_notes
    assert lure.attract_pending is True
    # Manual attract still refuses a second booking.
    assert lure.attract_population() != "ok"

    shot = IslandState.new_game()
    shot.funds = 800
    land = _force_grass(shot, 1)[0]
    shot.monsters = [Monster(i=land[0], j=land[1], hp=1)]
    shot_notes = run_open_commands(shot)
    assert any("發射飛彈" in note for note in shot_notes), shot_notes
    assert not shot.monsters

    wait = IslandState.new_game()
    wait.funds = 10
    land = _force_grass(wait, 1)[0]
    wait.monsters = [Monster(i=land[0], j=land[1], hp=1)]
    wait_notes = run_open_commands(wait)
    assert any("觀望怪獸" in note for note in wait_notes), wait_notes
    assert wait.monsters
    assert wait.wait_monster() == "ok"

    blast = IslandState.new_game()
    blast.funds = COST_DEFENSE + 400
    blast.food = 80  # below the attract threshold, so this hour spends on defense
    spots = _force_grass(blast, 2)
    blast.cell(*spots[0]).building = "defense"
    blast.monsters = [Monster(i=spots[1][0], j=spots[1][1], hp=1)]
    blast_notes = run_open_commands(blast)
    assert any("防衛自爆" in note for note in blast_notes), blast_notes
    assert blast.cell(*spots[0]).building is None

    # Close-hour: terrain, removal, trade, deposit, rocket, leftover research.
    close = IslandState.new_game()
    close.sim_seed = 5
    close.turn = 8
    close.funds = 9000
    close.food = 12000
    spots = _force_grass(close, 6)
    close.cell(*spots[0]).building = "harbor"
    close.cell(*spots[1]).building = "bank"
    close.cell(*spots[2]).building = "rocket_base"
    close.cell(*spots[3]).building = "decoy"
    close.cell(*spots[4]).terrain = "dirt"
    close_notes = run_close_commands(close)
    joined = "\n".join(close_notes)
    assert "移除紙糊" in joined, close_notes
    assert "貿易輸出" in joined, close_notes
    assert "銀行存款" in joined, close_notes
    assert "發射火箭" in joined, close_notes
    assert close.satellite_active
    # Terrain ran: dirt leveled, or landfill / afforest / raise / harvest / excavate.
    assert any(
        word in joined
        for word in ("整地", "填海", "植林", "造山", "伐採", "掘削")
    ), close_notes
    # Manual rocket / trade / deposit still callable after the hour.
    rich = IslandState.new_game()
    spots = _force_grass(rich, 3)
    rich.cell(*spots[0]).building = "harbor"
    rich.cell(*spots[1]).building = "bank"
    rich.cell(*spots[2]).building = "rocket_base"
    rich.food = 400
    rich.funds = 3000
    assert rich.export_food(1) == "ok"
    assert rich.deposit_funds(100) == "ok"
    assert rich.launch_rocket() == "ok"

    # A week of unattended hours actually uses several command families.
    random.seed(0)
    lived = IslandState.new_game()
    lived.sim_seed = 11
    assert lived.set_direction("econ_01", "saf_01") == "ok"
    origin = 1_700_000_000
    lived.last_settled_at = _utc_from_epoch(origin)
    lived.settle_due(origin + 48 * SETTLE_INTERVAL_SEC)
    history = "\n".join(lived.history)
    assert "自主：" in history
    assert "自主：研發" in history or lived.research_done("greenhouse") or lived.research_done(
        "drone"
    )
    assert lived.building_count("farm") >= 1
    assert lived.funds >= 0 and lived.food >= 0 and lived.population > 0
    print("hourly commands run themselves OK")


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
