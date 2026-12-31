"""Load ``hakoniwa/sql/hakoniwa_sim.sql`` and answer idle-turn queries.

The SQL file is the source of truth. Callers read rows from the in-memory
database this module builds; they do not keep a second copy of the numbers.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

SQL_PATH = Path(__file__).resolve().parent / "sql" / "hakoniwa_sim.sql"
# Repo-relative path recorded in the PR and in sim_constants.sql_path.
SQL_REPO_PATH = "hakoniwa/sql/hakoniwa_sim.sql"
# 島資訊三頁的顧問與成就內容。載在 hakoniwa_sim.sql 之後、同一個記憶體
# SQLite，所以兩邊的表與 sim_constants 可以互相引用；主要的 id 與文案都
# 留在 SQL，程式只負責解釋。
ADVISOR_SQL_PATH = Path(__file__).resolve().parent / "sql" / "advisor_content.sql"
ADVISOR_SQL_REPO_PATH = "hakoniwa/sql/advisor_content.sql"
# 島際關係與交戰。載在顧問 SQL 之後，同一個記憶體 SQLite。
RELATIONS_SQL_PATH = Path(__file__).resolve().parent / "sql" / "island_relations.sql"
RELATIONS_SQL_REPO_PATH = "hakoniwa/sql/island_relations.sql"

# One in-memory database shared by every thread that reads it (the hourly
# server settles on a worker thread; the UI reads on the main thread). Each
# thread gets its own connection object, because sqlite3 connections cannot
# cross threads, but they all see the same data. Every reload uses a fresh
# database name so a reset really discards the old rows.
_CACHE: Dict[str, object] = {}
_LOCAL = threading.local()
_LOCK = threading.Lock()
_GENERATION = [0]

Effect = Tuple[str, int]
# The island starts with seven cells; disasters keep their SQL amounts at or
# below this size and scale up as the island is reclaimed.
BASELINE_LAND = 7


def reset_cache() -> None:
    """Drop the cached database so the next read reloads the SQL file."""
    with _LOCK:
        root = _CACHE.pop("root", None)
        _CACHE.pop("uri", None)
        _LOCAL.con = None
        _LOCAL.gen = None
        if root is not None:
            root.close()


def _load_root() -> str:
    """Build the shared in-memory database once per process.

    ``hakoniwa_sim.sql`` creates the turn tables; ``advisor_content.sql`` is
    loaded straight after it in the same memory database, so the advisor pool,
    the advice lines, and the extra achievements live in SQL too and can read
    ``sim_constants``. ``island_relations.sql`` follows, so neighbour islands
    and attack numbers stay in SQL as well. A missing extra file only disables
    that layer.
    """
    script = SQL_PATH.read_text(encoding="utf-8")
    _GENERATION[0] += 1
    uri = f"file:hakoniwa_sim_{_GENERATION[0]}?mode=memory&cache=shared"
    root = sqlite3.connect(uri, uri=True, check_same_thread=False)
    root.row_factory = sqlite3.Row
    root.executescript(script)
    if ADVISOR_SQL_PATH.is_file():
        root.executescript(ADVISOR_SQL_PATH.read_text(encoding="utf-8"))
    if RELATIONS_SQL_PATH.is_file():
        root.executescript(RELATIONS_SQL_PATH.read_text(encoding="utf-8"))
    root.commit()
    _CACHE["root"] = root
    _CACHE["uri"] = uri
    return uri


def connect() -> sqlite3.Connection:
    """Return this thread's connection to the shared SQL database."""
    cached_uri = _CACHE.get("uri")
    con = getattr(_LOCAL, "con", None)
    if con is not None and getattr(_LOCAL, "uri", None) == cached_uri:
        return con
    if not SQL_PATH.is_file():
        raise FileNotFoundError(f"missing idle sim SQL: {SQL_PATH}")
    with _LOCK:
        uri = _CACHE.get("uri")
        if not uri:
            uri = _load_root()
        con = sqlite3.connect(str(uri), uri=True)
        con.row_factory = sqlite3.Row
    _LOCAL.con = con
    _LOCAL.uri = str(uri)
    return con


def _rows(sql: str, args: Sequence[object] = ()) -> List[sqlite3.Row]:
    return list(connect().execute(sql, args))


def constant_int(key: str, default: int) -> int:
    row = connect().execute(
        "SELECT value FROM sim_constants WHERE key = ?", (key,)
    ).fetchone()
    if row is None:
        return int(default)
    try:
        return int(str(row["value"]).strip())
    except (TypeError, ValueError):
        return int(default)


def axes() -> List[sqlite3.Row]:
    return _rows("SELECT id, label, sort FROM axes ORDER BY sort, id")


def policies() -> List[sqlite3.Row]:
    return _rows(
        """
        SELECT p.id, p.axis_id, p.label, p.sort, a.label AS axis_label
        FROM policies p
        JOIN axes a ON a.id = p.axis_id
        ORDER BY a.sort, p.sort, p.id
        """
    )


def policy_row(pid: str) -> Optional[sqlite3.Row]:
    if not pid:
        return None
    return connect().execute(
        """
        SELECT p.id, p.axis_id, p.label, p.sort, a.label AS axis_label
        FROM policies p
        JOIN axes a ON a.id = p.axis_id
        WHERE p.id = ?
        """,
        (pid,),
    ).fetchone()


def effects(pid: str) -> List[Effect]:
    rows = _rows(
        """
        SELECT stat, amount FROM policy_effects
        WHERE policy_id = ?
        ORDER BY stat
        """,
        (pid,),
    )
    return [(str(row["stat"]), int(row["amount"])) for row in rows]


def exclusion_reason(a: str, b: str) -> str:
    """Why these two policies cannot be selected together, or ''."""
    if not a or not b or a == b:
        return ""
    row = connect().execute(
        """
        SELECT reason FROM policy_exclusions
        WHERE (policy_a = ? AND policy_b = ?)
           OR (policy_a = ? AND policy_b = ?)
        """,
        (a, b, b, a),
    ).fetchone()
    return str(row["reason"]) if row else ""


def _pair_effects(table: str, col_a: str, col_b: str, a: str, b: str) -> List[Effect]:
    """Bonus rows for an unordered pair. Each stored row counts once."""
    if not a or not b or a == b:
        return []
    rows = _rows(
        f"""
        SELECT stat, amount FROM {table}
        WHERE ({col_a} = ? AND {col_b} = ?)
           OR ({col_a} = ? AND {col_b} = ?)
        ORDER BY stat, amount
        """,
        (a, b, b, a),
    )
    return [(str(row["stat"]), int(row["amount"])) for row in rows]


def axis_bonus(axis_a: str, axis_b: str) -> List[Effect]:
    return _pair_effects("axis_bonuses", "axis_a", "axis_b", axis_a, axis_b)


def policy_bonus(policy_a: str, policy_b: str) -> List[Effect]:
    return _pair_effects("policy_bonuses", "policy_a", "policy_b", policy_a, policy_b)


def building_row(kind: str) -> Optional[sqlite3.Row]:
    if not kind:
        return None
    return connect().execute(
        "SELECT id, label, category, blurb, auto_pool FROM buildings WHERE id = ?",
        (kind,),
    ).fetchone()


def building_blurb(kind: str) -> str:
    row = building_row(kind)
    return str(row["blurb"]) if row else ""


def spawn_rules() -> List[sqlite3.Row]:
    return _rows(
        """
        SELECT id, building_id, axis_id, weight, chance_bp, min_turn,
               min_pop, requires_building, max_count, min_funds, min_land
        FROM spawn_rules
        ORDER BY id
        """
    )


def building_yield(building_id: str) -> Tuple[int, int, int]:
    """Passive (funds, food, score) per turn contributed by one building.

    Late buildings carry their effect in these columns; older buildings keep
    their existing code paths and return zeros here.
    """
    if not building_id:
        return 0, 0, 0
    row = connect().execute(
        """
        SELECT funds_per_turn, food_per_turn, score
        FROM buildings
        WHERE id = ?
        """,
        (building_id,),
    ).fetchone()
    if row is None:
        return 0, 0, 0
    return (
        int(row["funds_per_turn"]),
        int(row["food_per_turn"]),
        int(row["score"]),
    )


def building_upkeep(building_id: str) -> int:
    """Per-turn funds cost of one building (0 for buildings without a cost)."""
    if not building_id:
        return 0
    row = connect().execute(
        "SELECT upkeep_per_turn FROM buildings WHERE id = ?",
        (building_id,),
    ).fetchone()
    return int(row["upkeep_per_turn"]) if row is not None else 0


def building_build_cost(building_id: str, land_count: int = 0) -> int:
    """Funds the idle sim pays to place one building (0 when it is free).

    The price also grows with the island: a big island's works cost more, so
    the late game keeps spending instead of piling up at the liquid cap.
    """
    if not building_id:
        return 0
    row = connect().execute(
        "SELECT build_cost FROM buildings WHERE id = ?",
        (building_id,),
    ).fetchone()
    if row is None:
        return 0
    base = int(row["build_cost"])
    if base <= 0:
        return 0
    per_land = constant_int("building_cost_land_bp", 0)
    extra = max(0, int(land_count) - BASELINE_LAND)
    return base + (base * per_land * extra) // 10000


def disaster_severity(disaster_id: str, land_count: int) -> int:
    """Percent multiplier for a disaster's effects on an island of this size.

    Grows with land beyond the starting seven cells: a small island sees the
    SQL amounts unchanged, a built-up island feels the same disaster harder
    instead of it turning into noise. 100 means unchanged.
    """
    if not disaster_id:
        return 100
    row = connect().execute(
        "SELECT severity_bp_per_land FROM disasters WHERE id = ?",
        (disaster_id,),
    ).fetchone()
    if row is None:
        return 100
    per_land = int(row["severity_bp_per_land"])
    extra = max(0, int(land_count) - BASELINE_LAND)
    return 100 + (per_land * extra) // 100


def disaster_effects_for(disaster_id: str, land_count: int) -> List[Effect]:
    """Disaster effects as this island feels them (severity scaled)."""
    pct = disaster_severity(disaster_id, land_count)
    out: List[Effect] = []
    for stat, amount in disaster_effects(disaster_id):
        if pct == 100:
            out.append((stat, amount))
        else:
            sign = 1 if amount > 0 else -1
            scaled = (abs(int(amount)) * pct + 50) // 100
            out.append((stat, sign * scaled))
    return out


def building_axis_effects(building_id: str) -> List[sqlite3.Row]:
    """How one placed building pushes the other axis (spawn weight or disaster)."""
    if not building_id:
        return []
    return _rows(
        """
        SELECT building_id, target_axis, kind, amount_bp
        FROM building_axis_effects
        WHERE building_id = ?
        ORDER BY id
        """,
        (building_id,),
    )


def disasters() -> List[sqlite3.Row]:
    return _rows(
        """
        SELECT id, label, chance_bp, mark, mark_r, mark_g, mark_b, mark_shape
        FROM disasters
        ORDER BY id
        """
    )


def disaster_visual(disaster_id: str) -> Optional[sqlite3.Row]:
    if not disaster_id:
        return None
    return connect().execute(
        """
        SELECT id, label, mark, mark_r, mark_g, mark_b, mark_shape
        FROM disasters
        WHERE id = ?
        """,
        (disaster_id,),
    ).fetchone()


def disaster_effects(disaster_id: str) -> List[Effect]:
    rows = _rows(
        """
        SELECT stat, amount FROM disaster_effects
        WHERE disaster_id = ?
        ORDER BY stat
        """,
        (disaster_id,),
    )
    return [(str(row["stat"]), int(row["amount"])) for row in rows]


def disaster_mitigations(disaster_id: str) -> List[sqlite3.Row]:
    """SQL rows that say which standing building reduces this disaster."""
    if not disaster_id:
        return []
    return _rows(
        """
        SELECT id, building_id, disaster_id, stat, reduce_amount
        FROM disaster_mitigations
        WHERE disaster_id = ?
        ORDER BY id
        """,
        (disaster_id,),
    )


def disaster_mods(disaster_id: str) -> List[Tuple[str, int]]:
    rows = _rows(
        """
        SELECT axis_id, chance_delta_bp FROM disaster_mods
        WHERE disaster_id = ?
        ORDER BY axis_id
        """,
        (disaster_id,),
    )
    return [(str(row["axis_id"]), int(row["chance_delta_bp"])) for row in rows]


def monster_stomp_effects() -> List[sqlite3.Row]:
    """Every stomp cost the tables define, in a stable order."""
    return _rows(
        """
        SELECT id, target, stat, amount, scale_bp_per_land,
               scale_bp_per_building, floor_abs, cap_abs, cap_share_bp,
               chance_bp
        FROM monster_stomp_effects
        ORDER BY id
        """
    )


def monster_stomp_amount(
    row, land_count: int, building_count: int, current: int = 0
) -> int:
    """One stomp cost as this island feels it.

    The row's amount is written for the starting seven cells and no buildings.
    Both the island's size and how built-up it is raise it, so a late island
    pays far more than a fresh one. ``floor_abs`` keeps a stomp from being
    nothing at the bottom end, ``cap_abs`` stops it from being absurd at the
    top, and ``cap_share_bp`` limits it to a share of the meter it is spending,
    so one bad hour can never empty a meter.
    """
    amount = abs(int(row["amount"]))
    if amount <= 0:
        return 0
    extra_land = max(0, int(land_count) - BASELINE_LAND)
    grown = 10000 + int(row["scale_bp_per_land"]) * extra_land
    grown += int(row["scale_bp_per_building"]) * max(0, int(building_count))
    scaled = (amount * grown + 5000) // 10000
    floor = int(row["floor_abs"])
    cap = int(row["cap_abs"])
    if cap > 0:
        scaled = min(scaled, cap)
    share = int(row["cap_share_bp"]) if "cap_share_bp" in row.keys() else 10000
    if share > 0 and int(current) > 0:
        scaled = min(scaled, max(floor, int(current) * share // 10000))
    return max(floor, scaled)


def season_cycle() -> List[sqlite3.Row]:
    """The four seasons in order, each with how many hours it lasts."""
    return _rows(
        """
        SELECT id, label, sort, hours, food_bp, funds_bp,
               disaster_chance_bp, blurb
        FROM seasons
        ORDER BY sort, id
        """
    )


def season_index(turn: int) -> int:
    """Which season a turn falls in. The cycle repeats forever."""
    rows = season_cycle()
    if not rows:
        return 0
    total = sum(max(1, int(row["hours"])) for row in rows)
    if total <= 0:
        return 0
    offset = (max(1, int(turn)) - 1) % total
    for index, row in enumerate(rows):
        span = max(1, int(row["hours"]))
        if offset < span:
            return index
        offset -= span
    return len(rows) - 1


def season_for_turn(turn: int):
    rows = season_cycle()
    if not rows:
        return None
    return rows[season_index(turn) % len(rows)]


def season_disaster_delta(season_id: str, disaster_id: str) -> int:
    """Extra chance (bp) one season gives one disaster."""
    if not season_id or not disaster_id:
        return 0
    row = connect().execute(
        """
        SELECT chance_delta_bp FROM season_disaster_mods
        WHERE season_id = ? AND disaster_id = ?
        """,
        (season_id, disaster_id),
    ).fetchone()
    return int(row["chance_delta_bp"]) if row is not None else 0


def monster_rows() -> List[sqlite3.Row]:
    """Every monster kind the tables define, in spawn-weight order."""
    return _rows(
        """
        SELECT id, label, color_r, color_g, color_b, glyph, hp, move_bp,
               dwell_turns, spawn_weight, min_turn, min_pop, blurb,
               extra_step_bp, harden_parity
        FROM monsters
        ORDER BY spawn_weight DESC, id
        """
    )


def monster_row(monster_id: str) -> Optional[sqlite3.Row]:
    if not monster_id:
        return None
    return connect().execute(
        """
        SELECT id, label, color_r, color_g, color_b, glyph, hp, move_bp,
               dwell_turns, spawn_weight, min_turn, min_pop, blurb,
               extra_step_bp, harden_parity
        FROM monsters
        WHERE id = ?
        """,
        (monster_id,),
    ).fetchone()


def monster_stomp_scale(monster_id: str, stat: str) -> int:
    """One monster's multiplier (bp) on one loss. 10000 = as written in the table."""
    if not monster_id or not stat:
        return 10000
    row = connect().execute(
        """
        SELECT scale_bp FROM monster_stomp_mods
        WHERE monster_id = ? AND stat = ?
        """,
        (monster_id, stat),
    ).fetchone()
    return int(row["scale_bp"]) if row is not None else 10000


def effect_summary(pid: str) -> str:
    """One short line of the stored amounts, for the direction picker."""
    labels = {
        "funds": "資金",
        "food": "糧食",
        "people": "人口",
        "military": "軍備",
    }
    parts: List[str] = []
    for stat, amount in effects(pid):
        name = labels.get(stat, stat)
        sign = f"+{amount}" if amount > 0 else str(amount)
        parts.append(f"{name}{sign}")
    return "、".join(parts)


# ------------------------------------------------------------- 顧問（秘書助理）
# 全部來自 advisor_content.sql。程式只解釋 stat／cmp；文案與數值都在 SQL。


def advisors() -> List[sqlite3.Row]:
    return _rows(
        """
        SELECT id, name, title, quip, blurb,
               color_r, color_g, color_b, accent_r, accent_g, accent_b
        FROM advisors
        ORDER BY sort, id
        """
    )


def advisor_row(advisor_id: str) -> Optional[sqlite3.Row]:
    if not advisor_id:
        return None
    return connect().execute(
        """
        SELECT id, name, title, quip, blurb,
               color_r, color_g, color_b, accent_r, accent_g, accent_b
        FROM advisors
        WHERE id = ?
        """,
        (advisor_id,),
    ).fetchone()


def advisor_effects(advisor_id: str) -> List[Effect]:
    """Basis-point bonuses for one advisor: funds／food／score."""
    if not advisor_id:
        return []
    rows = _rows(
        """
        SELECT stat, bp FROM advisor_effects
        WHERE advisor_id = ?
        ORDER BY stat
        """,
        (advisor_id,),
    )
    return [(str(row["stat"]), int(row["bp"])) for row in rows]


def advisor_advice() -> List[sqlite3.Row]:
    """Every advice line with its condition, priority, and weight."""
    return _rows(
        """
        SELECT id, advisor_id, metric, cmp, threshold,
               metric_b, cmp_b, threshold_b, priority, weight, text
        FROM advisor_advice
        ORDER BY priority DESC, id
        """
    )


def advisor_levels() -> List[sqlite3.Row]:
    """Seniority ladder: duty turns needed, and the bonus scale at each level."""
    return _rows(
        """
        SELECT level, duty_turns, scale_bp, label
        FROM advisor_levels
        ORDER BY level
        """
    )


def advisor_events() -> List[sqlite3.Row]:
    """Occasional advisor events, with their condition, chance, and effect."""
    return _rows(
        """
        SELECT id, advisor_id, metric, cmp, threshold, chance_bp, weight,
               title, text, funds, food, score
        FROM advisor_events
        ORDER BY id
        """
    )


# ------------------------------------------------------------- 成就（資料驅動）


def achievement_rows() -> List[sqlite3.Row]:
    """SQL-defined achievements. The four original ones stay in model."""
    return _rows(
        """
        SELECT id, label, blurb, metric, cmp, arg, threshold, points,
               funds_bp, food_bp, score_bp
        FROM achievements
        ORDER BY sort, id
        """
    )


def achievement_effects(achievement_id: str) -> List[Effect]:
    """Per-turn bonus of one achievement, as (stat, basis points)."""
    if not achievement_id:
        return []
    row = connect().execute(
        "SELECT funds_bp, food_bp, score_bp FROM achievements WHERE id = ?",
        (achievement_id,),
    ).fetchone()
    if row is None:
        # Original achievements live in model.py and carry no percent bonus.
        return []
    out: List[Effect] = []
    for stat in ("funds", "food", "score"):
        bp = int(row[f"{stat}_bp"])
        if bp:
            out.append((stat, bp))
    return out


def achievement_unlocks(achievement_id: str) -> List[sqlite3.Row]:
    if not achievement_id:
        return []
    return _rows(
        """
        SELECT achievement_id, building_id, kind, amount_bp
        FROM achievement_unlocks
        WHERE achievement_id = ?
        ORDER BY building_id, kind
        """,
        (achievement_id,),
    )


def neighbor_island_rows() -> List[sqlite3.Row]:
    """NPC islands the hourly settle runs beside the home island."""
    try:
        return _rows("SELECT * FROM neighbor_islands ORDER BY sort, id")
    except sqlite3.OperationalError:
        return []


def axis_temper(axis_id: str) -> Tuple[int, int]:
    """(hostility, affinity) for one policy axis. Missing axis → idle constants."""
    if not axis_id:
        return (
            constant_int("relation_idle_hostility", 1),
            constant_int("relation_idle_affinity", 1),
        )
    try:
        row = connect().execute(
            "SELECT hostility, affinity FROM axis_temper WHERE axis_id = ?",
            (axis_id,),
        ).fetchone()
    except sqlite3.OperationalError:
        row = None
    if row is None:
        return (
            constant_int("relation_idle_hostility", 1),
            constant_int("relation_idle_affinity", 1),
        )
    return int(row["hostility"]), int(row["affinity"])


def relation_bands() -> List[sqlite3.Row]:
    try:
        return _rows("SELECT * FROM relation_bands ORDER BY sort, id")
    except sqlite3.OperationalError:
        return []


def relation_band_for(score: int) -> Optional[sqlite3.Row]:
    score = int(score)
    for row in relation_bands():
        if int(row["min_score"]) <= score <= int(row["max_score"]):
            return row
    return None


def island_attacks() -> List[sqlite3.Row]:
    try:
        return _rows("SELECT * FROM island_attacks ORDER BY weight DESC, id")
    except sqlite3.OperationalError:
        return []


def island_attack_effects(attack_id: str) -> List[sqlite3.Row]:
    try:
        return _rows(
            """
            SELECT stat, amount, scale_per_10_military
            FROM island_attack_effects
            WHERE attack_id = ?
            ORDER BY stat
            """,
            (attack_id,),
        )
    except sqlite3.OperationalError:
        return []


def weathers() -> List[sqlite3.Row]:
    try:
        return _rows("SELECT id, label, weight, blurb FROM weathers ORDER BY id")
    except sqlite3.OperationalError:
        return []


def weather_effects(weather_id: str) -> List[sqlite3.Row]:
    if not weather_id:
        return []
    try:
        return _rows(
            """
            SELECT weather_id, kind, amount, chance_bp
            FROM weather_effects
            WHERE weather_id = ?
            ORDER BY kind
            """,
            (weather_id,),
        )
    except sqlite3.OperationalError:
        return []


def season_weather_delta(season_id: str, weather_id: str) -> int:
    if not season_id or not weather_id:
        return 0
    try:
        row = connect().execute(
            """
            SELECT weight_delta FROM season_weather_mods
            WHERE season_id = ? AND weather_id = ?
            """,
            (season_id, weather_id),
        ).fetchone()
    except sqlite3.OperationalError:
        return 0
    return int(row["weight_delta"]) if row is not None else 0


def island_events() -> List[sqlite3.Row]:
    try:
        return _rows("SELECT * FROM island_events ORDER BY id")
    except sqlite3.OperationalError:
        return []


def island_event(event_id: str) -> Optional[sqlite3.Row]:
    if not event_id:
        return None
    try:
        return connect().execute(
            "SELECT * FROM island_events WHERE id = ?", (event_id,)
        ).fetchone()
    except sqlite3.OperationalError:
        return None


def season_event_delta(season_id: str, event_id: str) -> int:
    if not season_id or not event_id:
        return 0
    try:
        row = connect().execute(
            """
            SELECT chance_delta_bp FROM season_event_mods
            WHERE season_id = ? AND event_id = ?
            """,
            (season_id, event_id),
        ).fetchone()
    except sqlite3.OperationalError:
        return 0
    return int(row["chance_delta_bp"]) if row is not None else 0


def island_event_label(event_id: str) -> str:
    row = island_event(event_id)
    return str(row["label"]) if row is not None else event_id


def achievement_spawn_weight_bp(building_id: str, earned: Sequence[str]) -> int:
    """Extra spawn weight (bp) earned achievements give one building."""
    if not building_id or not earned:
        return 0
    marks = ",".join("?" for _ in earned)
    rows = _rows(
        f"""
        SELECT amount_bp FROM achievement_unlocks
        WHERE building_id = ? AND kind = 'spawn_weight'
          AND achievement_id IN ({marks})
        """,
        (building_id, *earned),
    )
    return sum(int(row["amount_bp"]) for row in rows)
