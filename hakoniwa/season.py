"""The island's four seasons, read from ``seasons`` in the sim SQL.

A full cycle is 168 hours, so one week of play passes through all four once.
Each season bends the per-cell base food and tax yields and shifts the hourly
disaster chance; ``season_disaster_mods`` then makes some disasters likelier
and others rarer. The first season (春) is deliberately neutral, so a short
run looks exactly like it did before the cycle existed.
"""

from __future__ import annotations

from typing import List, Optional

from .simdb import season_cycle, season_disaster_delta, season_for_turn


def current_season(state):
    """The season row this state's turn falls in, or None when the table is empty."""
    return season_for_turn(int(getattr(state, "turn", 1) or 1))


def yield_percent(state, kind: str) -> int:
    """Percent applied to one base yield: ``food`` or ``funds``. 100 = unchanged."""
    row = current_season(state)
    if row is None:
        return 100
    key = "food_bp" if kind == "food" else "funds_bp"
    return max(0, int(row[key])) * 100 // 10000


def scaled_yield(state, base: int, kind: str) -> int:
    """One season-adjusted base yield on this island."""
    percent = yield_percent(state, kind)
    if percent == 100:
        return int(base)
    return (int(base) * percent + 50) // 100


def disaster_chance_delta(state) -> int:
    """Basis points this season adds to the hourly disaster chance."""
    row = current_season(state)
    return int(row["disaster_chance_bp"]) if row is not None else 0


def disaster_weight_delta(state, disaster_id: str) -> int:
    """Basis points this season adds to one disaster's selection weight."""
    row = current_season(state)
    if row is None:
        return 0
    return season_disaster_delta(str(row["id"]), disaster_id)


def change_note(state) -> str:
    """The log line for the hour a new season starts; '' on other hours."""
    row = current_season(state)
    if row is None:
        return ""
    turn = max(1, int(getattr(state, "turn", 1) or 1))
    previous = season_for_turn(turn - 1)
    if previous is not None and str(previous["id"]) == str(row["id"]):
        return ""
    return f"季節轉為{row['label']}：{row['blurb']}"


def season_line(state) -> str:
    """One line for 資訊 → 基本資料."""
    row = current_season(state)
    if row is None:
        return "季節：—"
    hours = int(row["hours"])
    turn = max(1, int(getattr(state, "turn", 1) or 1))
    total = sum_max_hours()
    offset = (turn - 1) % total if total else 0
    passed = 0
    for other in season_cycle():
        span = max(1, int(other["hours"]))
        if str(other["id"]) == str(row["id"]):
            hours_left = span - (offset - passed)
            break
        passed += span
    else:
        hours_left = hours
    return (
        f"季節：{row['label']}（{row['blurb']}；剩 {max(1, hours_left)} 小時）"
    )


def sum_max_hours() -> int:
    """Hours in one full cycle."""
    return sum(max(1, int(row["hours"])) for row in season_cycle()) or 0


def season_rows() -> List:
    return list(season_cycle())
