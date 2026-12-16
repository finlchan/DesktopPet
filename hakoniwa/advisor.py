"""秘書顧問（顧問助理）：池子、加成、每小時一句建議。

The roster, the quips, the bonus percentages, and every advice line live in
``hakoniwa/sql/advisor_content.sql``. This module only reads them and decides
which line fits the island right now, so content can grow without code.

The bonus reaches the hourly settlement the same way a policy bonus does: it is
read from SQL, turned into integer 資金／糧食 amounts on that hour's base
production, and written into the same 歷史記錄 as the policy line. 分數 is a
stock, so its percent is applied inside ``IslandState.island_score``.
"""

from __future__ import annotations

import random
import re
from typing import Dict, List, Optional, Tuple

from .simdb import (
    advisor_advice,
    advisor_effects,
    advisor_row,
    advisors,
    constant_int,
)

# 建議裡可以出現的狀態指標。順序就是文件順序。
ADVICE_METRICS = (
    "turn",
    "land",
    "free_land",
    "population",
    "funds",
    "food",
    "score",
    "codex",
    "buildings",
    "late_facilities",
    "upgrades",
    "max_level",
    "disasters",
)

STAT_LABELS = {"funds": "資金", "food": "糧食", "score": "分數"}

# 災害「頻繁」看最近這麼多回合。
RECENT_DISASTER_TURNS = 24


def advisor_pool() -> List:
    """Every advisor row in SQL order."""
    return list(advisors())


def advisor_name(advisor_id: str) -> str:
    row = advisor_row(advisor_id)
    return str(row["name"]) if row is not None else ""


def palette(advisor_id: str) -> Tuple[Tuple[int, int, int], Tuple[int, int, int]]:
    """(body, accent) colors for the 2D placeholder figure."""
    row = advisor_row(advisor_id)
    if row is None:
        return (120, 120, 130), (60, 60, 70)
    return (
        (int(row["color_r"]), int(row["color_g"]), int(row["color_b"])),
        (int(row["accent_r"]), int(row["accent_g"]), int(row["accent_b"])),
    )


def effect_text(advisor_id: str) -> str:
    """「資金 +8%、糧食 +4%」 for one advisor, from its SQL rows."""
    parts: List[str] = []
    for stat, bp in advisor_effects(advisor_id):
        if not bp:
            continue
        parts.append(f"{STAT_LABELS.get(stat, stat)} +{_percent(bp)}")
    return "、".join(parts)


def _percent(bp: int) -> str:
    value = f"{bp / 100:.1f}".rstrip("0").rstrip(".")
    return f"{value}%"


def baseline_production(state) -> Tuple[int, int]:
    """The hour's SQL base turnover the advisor percent is charged against.

    Land tax plus 自給糧食 plus the table yields of standing buildings — the
    same numbers ``next_turn`` posts, without labour or random parts, so the
    preview and the settled hour always agree.
    """
    land = state.land_count()
    funds = constant_int("funds_per_land", 0) * land
    food = constant_int("food_per_land", 0) * land
    table_funds, table_food = state._building_table_yields()
    return funds + table_funds, food + table_food


def advisor_only_bp(state, advisor_id: str = "") -> Dict[str, int]:
    """The appointed advisor's own bonus after the seniority scale (no achievements)."""
    key = str(advisor_id or getattr(state, "advisor_id", "") or "")
    if not key:
        return {}
    row = level_for_duty(duty_turns(state, key))
    scale = int(row["scale_bp"]) if row is not None else 10000
    out: Dict[str, int] = {}
    for stat, bp in advisor_effects(key):
        out[stat] = out.get(stat, 0) + int(bp) * scale // 10000
    return out


def bonus_bp(state) -> Dict[str, int]:
    """Total per-turn bonus in basis points: advisor (scaled by seniority) + achievements."""
    from .achievements import earned_bonus_bp

    total: Dict[str, int] = {}
    for stat, bp in advisor_only_bp(state).items():
        total[stat] = total.get(stat, 0) + int(bp)
    for stat, bp in earned_bonus_bp(state).items():
        total[stat] = total.get(stat, 0) + int(bp)
    return total


# ------------------------------------------------------------------ 顧問養成
# 任職回合累積成熟練度；等級把「顧問自己的」加成按 advisor_levels.scale_bp
# 放大。熟練度存在島上（每位顧問各一份），換人不會歸零。


def duty_turns(state, advisor_id: str = "") -> int:
    """Accumulated duty turns for one advisor (the appointed one by default)."""
    key = str(advisor_id or getattr(state, "advisor_id", "") or "")
    if not key:
        return 0
    return int(getattr(state, "advisor_duty", {}).get(key, 0))


def level_rows() -> List:
    from .simdb import advisor_levels

    return list(advisor_levels())


def level_for_duty(duty: int) -> object:
    """The highest ladder row this many duty turns has reached."""
    rows = level_rows()
    if not rows:
        return None
    reached = rows[0]
    for row in rows:
        if int(duty) >= int(row["duty_turns"]):
            reached = row
    return reached


def current_level(state) -> object:
    """The ladder row for the advisor on duty right now (None with no advisor)."""
    if not str(getattr(state, "advisor_id", "") or ""):
        return None
    return level_for_duty(duty_turns(state))


def advisor_scale_bp(state) -> int:
    """Bonus multiplier for the advisor on duty, from the SQL ladder."""
    row = current_level(state)
    return int(row["scale_bp"]) if row is not None else 10000


def level_text(state) -> str:
    """「Lv.3 熟手（任職 41 小時，加成 ×1.22）」 for the page."""
    row = current_level(state)
    if row is None:
        return "未指派顧問"
    duty = duty_turns(state)
    scale = int(row["scale_bp"]) / 10000
    return (
        f"Lv.{int(row['level'])} {str(row['label'])}"
        f"（任職 {duty} 小時，加成 ×{scale:.2f}）"
    )


def next_level_text(state) -> str:
    """How far the next rung is, or '' at the top."""
    row = current_level(state)
    if row is None:
        return ""
    rows = level_rows()
    nxt = [r for r in rows if int(r["level"]) == int(row["level"]) + 1]
    if not nxt:
        return "已達最高等級"
    need = int(nxt[0]["duty_turns"]) - duty_turns(state)
    return f"再任職 {max(0, need)} 小時升 Lv.{int(nxt[0]['level'])}"


def advance_duty(state) -> List[str]:
    """One settled hour on duty. Returns a note when a level is reached."""
    advisor_id = str(getattr(state, "advisor_id", "") or "")
    if not advisor_id:
        return []
    before = current_level(state)
    duty = dict(getattr(state, "advisor_duty", {}) or {})
    duty[advisor_id] = int(duty.get(advisor_id, 0)) + 1
    state.advisor_duty = duty
    after = current_level(state)
    if after is None or before is None:
        return []
    if int(after["level"]) == int(before["level"]):
        return []
    return [
        f"顧問成長：{advisor_name(advisor_id)} 升到 Lv.{int(after['level'])}"
        f" {str(after['label'])}（加成 ×{int(after['scale_bp']) / 10000:.2f}）"
    ]


# ------------------------------------------------------------------ 顧問事件


def roll_event(state, rng: Optional[random.Random] = None) -> Optional[Dict[str, object]]:
    """One occasional SQL event for the advisor on duty, or None.

    Each candidate row carries its own hourly chance and an eligibility
    condition on the island's current numbers, so the same island does not see
    the same event every week.
    """
    from .simdb import advisor_events

    advisor_id = str(getattr(state, "advisor_id", "") or "")
    if not advisor_id:
        return None
    values = metrics(state)
    eligible = []
    for row in advisor_events():
        owner = str(row["advisor_id"] or "")
        if owner and owner != advisor_id:
            continue
        metric = str(row["metric"])
        if metric not in values:
            continue
        if not _compare(values[metric], str(row["cmp"]), int(row["threshold"])):
            continue
        if int(row["weight"]) <= 0 or int(row["chance_bp"]) <= 0:
            continue
        eligible.append(row)
    if not eligible:
        return None
    if rng is None:
        rng = _turn_rng(state, "event")
    total = sum(int(row["chance_bp"]) for row in eligible)
    if rng.randrange(10000) >= min(10000, total):
        return None
    weights = [max(1, int(row["weight"])) for row in eligible]
    pick = total and rng.randrange(sum(weights)) or 0
    acc = 0
    chosen = eligible[-1]
    for row, weight in zip(eligible, weights):
        acc += weight
        if pick < acc:
            chosen = row
            break
    # {advisor} must be substituted before fill_text, which strips unknown
    # placeholders (it would otherwise treat the name as a missing metric).
    text = str(chosen["text"]).replace("{advisor}", advisor_name(advisor_id))
    return {
        "id": int(chosen["id"]),
        "title": str(chosen["title"]),
        "text": fill_text(text, values),
        "funds": int(chosen["funds"]),
        "food": int(chosen["food"]),
        "score": int(chosen["score"]),
    }


def apply_event(state, event: Dict[str, object]) -> str:
    """Apply one event's small effect and return the log line for it.

    Funds and food clip at zero, and the line prints only what actually landed,
    so the 歷史記錄 still adds up to the meters.
    """
    want_funds = int(event.get("funds") or 0)
    want_food = int(event.get("food") or 0)
    funds = 0
    food = 0
    if want_funds:
        before = int(state.funds)
        state.funds = max(0, before + want_funds)
        funds = int(state.funds) - before
    if want_food:
        before = int(state.food)
        state.food = max(0, before + want_food)
        food = int(state.food) - before
    score = int(event.get("score") or 0)
    if score:
        # 分數是存量，直接記在島上的一個加成欄，不經轉輪。
        state.advisor_score = int(getattr(state, "advisor_score", 0) or 0) + score
    bits: List[str] = []
    if funds:
        bits.append(f"資金 {funds:+d}")
    if food:
        bits.append(f"糧食 {food:+d}")
    if score:
        bits.append(f"分數 {score:+d}")
    tail = f"（{'、'.join(bits)}）" if bits else ""
    state.note_advisor_event(int(event.get("id") or 0))
    return f"顧問事件・{str(event.get('title') or '')}：{str(event.get('text') or '')}{tail}"


def basis_points(base: int, bp: int) -> int:
    """``bp`` basis points of ``base``, rounded half up. Never negative."""
    base = int(base)
    bp = int(bp)
    if base <= 0 or bp <= 0:
        return 0
    return (base * bp + 5000) // 10000


def bonus_deltas(state) -> Dict[str, int]:
    """The 資金／糧食 the advisor and achievements add to this hour."""
    totals = bonus_bp(state)
    funds_base, food_base = baseline_production(state)
    return {
        "funds": basis_points(funds_base, totals.get("funds", 0)),
        "food": basis_points(food_base, totals.get("food", 0)),
    }


def bonus_line(state) -> str:
    """One 歷史記錄 line naming where the bonus came from, or ''.

    The percentages carry no ``+``/``-`` sign, so the reconcile check that adds
    up every 資金／糧食 line in the history still totals exactly the meters: only
    the trailing amounts after the colon moved any money or food. The line also
    starts with 顧問加成 / 成就加成 so 歷史記錄 keeps it.
    """
    deltas = bonus_deltas(state)
    bits: List[str] = []
    if deltas["funds"]:
        bits.append(f"資金 +{deltas['funds']}")
    if deltas["food"]:
        bits.append(f"糧食 +{deltas['food']}")
    if not bits:
        return ""
    who = advisor_name(str(getattr(state, "advisor_id", "") or ""))
    totals = bonus_bp(state)
    percent_bits = [
        f"{STAT_LABELS[stat]} {_percent(totals[stat])}"
        for stat in ("funds", "food", "score")
        if totals.get(stat)
    ]
    percent = f"（{'、'.join(percent_bits)}）" if percent_bits else ""
    if who:
        head = f"顧問加成 {who}{percent}"
    else:
        head = f"成就加成{percent}"
    return f"{head}：" + "、".join(bits)


def recent_disasters(state) -> int:
    """Disaster strikes in the last ``RECENT_DISASTER_TURNS`` turns.

    Recorded on the island itself (``disaster_turns``) when the idle turn names
    a disaster, and saved with the island, so both the advice lines and the
    achievements read the same number after a reopen.
    """
    floor = int(getattr(state, "turn", 0)) - RECENT_DISASTER_TURNS
    return sum(1 for turn in getattr(state, "disaster_turns", []) if int(turn) > floor)


def metrics(state) -> Dict[str, int]:
    """Every number the advice conditions and achievement checks can read."""
    from .model import SPAWN_ONLY_BUILDINGS

    land = state.land_count()
    free_land = sum(
        1
        for row in state.cells
        for cell in row
        if cell.terrain == "grass" and not cell.building
    )
    buildings = 0
    late = 0
    upgrades = 0
    max_level = 0
    for row in state.cells:
        for cell in row:
            if not cell.building:
                continue
            buildings += 1
            if cell.building in SPAWN_ONLY_BUILDINGS:
                late += 1
            level = int(cell.level)
            upgrades += level
            if level > max_level:
                max_level = level
    return {
        "turn": int(state.turn),
        "land": land,
        "free_land": free_land,
        "population": int(state.population),
        "funds": int(state.funds),
        "food": int(state.food),
        "score": int(state.island_score()),
        "codex": len(state.codex),
        "buildings": buildings,
        "late_facilities": late,
        "upgrades": upgrades,
        "max_level": max_level,
        "disasters": recent_disasters(state),
    }


def _compare(value: int, op: str, threshold: int) -> bool:
    op = (op or "").strip().lower()
    if op in ("always", ""):
        return True
    if op == "lt":
        return value < threshold
    if op == "le":
        return value <= threshold
    if op == "gt":
        return value > threshold
    if op == "ge":
        return value >= threshold
    if op == "eq":
        return value == threshold
    return False


def _row_matches(state, values: Dict[str, int], row) -> bool:
    advisor_id = str(row["advisor_id"] or "")
    if advisor_id and advisor_id != str(getattr(state, "advisor_id", "") or ""):
        return False
    metric = str(row["metric"])
    if metric not in values and metric != "always":
        return False
    if metric != "always" and not _compare(
        values[metric], str(row["cmp"]), int(row["threshold"])
    ):
        return False
    metric_b = str(row["metric_b"] or "")
    if metric_b:
        if metric_b not in values:
            return False
        if not _compare(values[metric_b], str(row["cmp_b"]), int(row["threshold_b"])):
            return False
    return True


def fill_text(text: str, values: Dict[str, int]) -> str:
    """Replace ``{metric}`` placeholders with this hour's numbers.

    An unknown placeholder is dropped rather than shown to the player; the
    smoke check rejects one in the SQL so it never gets that far.
    """
    out = str(text)
    for key, value in values.items():
        out = out.replace("{" + key + "}", str(int(value)))
    return re.sub(r"\{[a-z_]*\}", "", out)


def placeholders(text: str) -> List[str]:
    """Metric names an advice line asks for, in order of appearance."""
    return re.findall(r"\{([a-z_]+)\}", str(text))


def pick_advice(state, rng: Optional[random.Random] = None) -> Dict[str, str]:
    """Choose one SQL advice line that fits the island as it stands now.

    High-priority conditions (糧食見底, 資金見底, …) win; roughly a quarter of
    the hours step down a band so a steady island still changes what she says.
    The line said last hour is not repeated while another candidate exists.
    """
    values = metrics(state)
    rows = [row for row in advisor_advice() if _row_matches(state, values, row)]
    if not rows:
        return {"key": "", "text": "島上一切正常。", "advisor": advisor_name(state.advisor_id)}
    bands: Dict[int, List] = {}
    for row in rows:
        bands.setdefault(int(row["priority"]), []).append(row)
    order = sorted(bands, reverse=True)
    if rng is None:
        rng = _turn_rng(state)
    index = 0
    if len(order) > 1 and rng.randrange(100) < 25:
        index = 1
    band = bands[order[index]]
    last = str(getattr(state, "advisor_advice_key", "") or "")
    alternatives = [row for row in band if str(row["id"]) != last]
    if alternatives:
        band = alternatives
    weights = [max(1, int(row["weight"])) for row in band]
    total = sum(weights)
    roll = rng.randrange(total)
    acc = 0
    chosen = band[-1]
    for row, weight in zip(band, weights):
        acc += weight
        if roll < acc:
            chosen = row
            break
    return {
        "key": str(chosen["id"]),
        "text": fill_text(str(chosen["text"]), values),
        "advisor": advisor_name(state.advisor_id),
        "priority": int(chosen["priority"]),
    }


def _turn_rng(state, tag: str = "advice") -> random.Random:
    """Per-hour RNG, same idea as the spawn／disaster rolls: replayable."""
    seed = int(getattr(state, "sim_seed", 0) or 0)
    turn = int(getattr(state, "turn", 0) or 0)
    n = 2166136261
    for ch in f"{seed}:{turn}:{tag}":
        n = ((n ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return random.Random(n or 1)


def advice_now(state) -> str:
    """The line the page shows before the next settle (pure, no side effect)."""
    text = str(getattr(state, "advisor_advice_text", "") or "")
    if text:
        return text
    return pick_advice(state)["text"]


def apply_hourly_bonus(state) -> List[str]:
    """Add this hour's advisor + achievement percent to 資金 and 糧食.

    Called after production is posted and before upkeep, so the bonus counts as
    income and the 歷史記錄 line sits next to the production lines it came from.
    """
    deltas = bonus_deltas(state)
    if deltas["funds"]:
        state.funds = max(0, int(state.funds) + int(deltas["funds"]))
    if deltas["food"]:
        state.food = max(0, int(state.food) + int(deltas["food"]))
    line = bonus_line(state)
    return [line] if line else []


def hourly_advice(state, disaster_label: str = "") -> List[str]:
    """The advisor's hour: seniority, one event, then one SQL advice line."""
    if disaster_label:
        state.note_disaster(int(state.turn))
    if not str(getattr(state, "advisor_id", "") or ""):
        state.advisor_advice_key = ""
        state.advisor_advice_text = ""
        return []
    lines: List[str] = []
    # 任職一小時 → 熟練度累積；升級時寫一行。
    lines.extend(advance_duty(state))
    # 偶發事件：SQL 的機率與條件，一週會看到數次。
    event = roll_event(state)
    if event is not None:
        lines.append(apply_event(state, event))
    picked = pick_advice(state)
    state.advisor_advice_key = picked["key"]
    state.advisor_advice_text = picked["text"]
    lines.append(f"建議：{picked['text']}")
    return lines


def cost_to_appoint() -> int:
    return constant_int("advisor_switch_cost", 0)
