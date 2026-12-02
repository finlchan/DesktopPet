"""Alignment(3) — query an Alignment(2) OSCH2_AOut workbook.

Alignment(2) imports design elements and writes a densified sheet.
Alignment(3) reads that sheet back. Centreline (SOP) and both edges
are already on the row:

    CHAINAGE
    EASTING, NORTHING, LEVEL                         centreline / SOP
    LHS_EASTING_OFFSET, LHS_NORTHING_OFFSET, LHS_LEVEL_OFFSET
    RHS_EASTING_OFFSET, RHS_NORTHING_OFFSET, RHS_LEVEL_OFFSET

Chainage and survey queries call the same Alignment(2) functions
(``design_at_chainage``, ``edge_en_at_chainage``, ``survey_vs_design``).
Section 2 keeps the centreline (SOP) comparison and repeats that same
``survey_vs_design`` comparison against the LHS and RHS edge lines.
Crossfall % and width are recovered per station from the edge columns
(the AOut file does not store OSCH3_LRHS). Longitudinal fall is the
instantaneous rise/run of the centreline LEVEL column, the same
GRADE% quantity Alignment(2) prints under Level.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import alignment2 as a2

AlignPoint = a2.AlignPoint

# Canonical OSCH2_AOut headers, then accepted aliases (already normalized).
_FIELDS: Tuple[str, ...] = (
    "chainage",
    "easting",
    "northing",
    "level",
    "lhs_easting",
    "lhs_northing",
    "lhs_level",
    "rhs_easting",
    "rhs_northing",
    "rhs_level",
)

_ALIASES: Dict[str, Tuple[str, ...]] = {
    "chainage": ("chainage", "ch"),
    "easting": (
        "easting",
        "sopeasting",
        "cleasting",
        "centrelineeasting",
        "centerlineeasting",
    ),
    "northing": (
        "northing",
        "sopnorthing",
        "clnorthing",
        "centrelinenorthing",
        "centerlinenorthing",
    ),
    "level": (
        "level",
        "soplevel",
        "cllevel",
        "centrelinelevel",
        "centerlinelevel",
        "lv",
        "rl",
    ),
    "lhs_easting": ("lhseastingoffset", "lhseasting", "lhse"),
    "lhs_northing": ("lhsnorthingoffset", "lhsnorthing", "lhsn"),
    "lhs_level": ("lhsleveloffset", "lhslevel", "lhslv"),
    "rhs_easting": ("rhseastingoffset", "rhseasting", "rhse"),
    "rhs_northing": ("rhsnorthingoffset", "rhsnorthing", "rhsn"),
    "rhs_level": ("rhsleveloffset", "rhslevel", "rhslv"),
}

_ROW_KEYS: Tuple[str, ...] = (
    "chainage",
    "easting",
    "northing",
    "level",
    "lhs_easting",
    "lhs_northing",
    "lhs_level",
    "rhs_easting",
    "rhs_northing",
    "rhs_level",
)


def _header_column_map(row: Sequence[Any]) -> Optional[Dict[str, int]]:
    """Map field name → column index when this row is an AOut header."""
    labels = [a2._norm_header(cell) for cell in row]
    found: Dict[str, int] = {}
    for field in _FIELDS:
        for alias in _ALIASES[field]:
            if alias in labels:
                found[field] = labels.index(alias)
                break
    if len(found) != len(_FIELDS):
        return None
    return found


def _locate_table(rows: Sequence[Sequence[Any]]) -> Tuple[int, Dict[str, int]]:
    limit = min(len(rows), 40)
    for index in range(limit):
        mapping = _header_column_map(rows[index])
        if mapping is not None:
            return index, mapping
    raise ValueError(
        "No OSCH2_AOut header row "
        "(CHAINAGE, EASTING, NORTHING, LEVEL, "
        "LHS_EASTING_OFFSET, LHS_NORTHING_OFFSET, LHS_LEVEL_OFFSET, "
        "RHS_EASTING_OFFSET, RHS_NORTHING_OFFSET, RHS_LEVEL_OFFSET)"
    )


def _sheet_rows(sheets: Dict[str, List[List[Any]]]) -> List[List[Any]]:
    preferred: List[List[Any]] = []
    try:
        preferred = a2._find_sheet(sheets, "OSCH2_AOut", "OSCH2_AOUT")
    except ValueError:
        preferred = []
    if preferred:
        try:
            _locate_table(preferred)
            return preferred
        except ValueError:
            pass
    for rows in sheets.values():
        try:
            _locate_table(rows)
        except ValueError:
            continue
        return rows
    raise ValueError(
        "Workbook has no OSCH2_AOut sheet "
        f"(found: {', '.join(sheets.keys()) or 'none'})"
    )


def _station_cross(row: Dict[str, float]) -> Dict[str, float]:
    """Crossfall % and width implied by this station's edge columns."""
    east = row["easting"]
    north = row["northing"]
    level = row["level"]
    llen = math.hypot(row["lhs_easting"] - east, row["lhs_northing"] - north)
    rlen = math.hypot(row["rhs_easting"] - east, row["rhs_northing"] - north)
    left_fall = 0.0 if llen < 1e-9 else (row["lhs_level"] - level) / llen * 100.0
    right_fall = 0.0 if rlen < 1e-9 else (row["rhs_level"] - level) / rlen * 100.0
    return {
        "chainage": row["chainage"],
        "left_fall": left_fall,
        "right_fall": right_fall,
        "left_len": llen,
        "right_len": rlen,
    }


def parse_aout_workbook(path: str | Path) -> Dict[str, Any]:
    """Load an OSCH2_AOut workbook into Alignment(2) query tables.

    Returns rows (densified AOut dicts), points (centreline ch/E/N/Lv),
    crossfall (recovered per station), and meta.
    """
    sheets = a2._load_workbook_sheets(Path(path))
    rows = _sheet_rows(sheets)
    header_at, columns = _locate_table(rows)
    parsed: List[Dict[str, float]] = []
    for raw in rows[header_at + 1 :]:
        if not raw or all(cell is None or cell == "" for cell in raw):
            continue
        values: Dict[str, float] = {}
        missing = False
        for key in _ROW_KEYS:
            number = a2._cell_float(raw[columns[key]] if columns[key] < len(raw) else None)
            if number is None:
                missing = True
                break
            values[key] = number
        if missing:
            continue
        parsed.append(values)
    if len(parsed) < 2:
        raise ValueError("Need ≥2 OSCH2_AOut stations")
    parsed.sort(key=lambda row: row["chainage"])
    deduped: List[Dict[str, float]] = [parsed[0]]
    for row in parsed[1:]:
        if abs(row["chainage"] - deduped[-1]["chainage"]) < 1e-9:
            deduped[-1] = row
        else:
            deduped.append(row)
    if len(deduped) < 2:
        raise ValueError("Need ≥2 OSCH2_AOut stations")
    points: List[AlignPoint] = [
        (row["chainage"], row["easting"], row["northing"], row["level"])
        for row in deduped
    ]
    cross = [_station_cross(row) for row in deduped]
    return {
        "rows": deduped,
        "points": points,
        "crossfall": cross,
        "meta": {
            "ch_start": points[0][0],
            "ch_end": points[-1][0],
            "count": len(points),
        },
    }


def longitudinal_grade_at(points: Sequence[AlignPoint], chainage: float) -> float:
    """d(level)/d(chainage) from densified centreline levels.

    Central difference at each station, then the same linear bracket as
    ``design_at_chainage``. On a parabolic vertical curve sampled at a
    steady interval that difference is the instantaneous grade.
    Positive raises level as chainage increases (Alignment(2) GRADE%).
    """
    if len(points) < 2:
        raise ValueError("Import an OSCH2_AOut Excel first")
    grades: List[float] = []
    last = len(points) - 1
    for index in range(len(points)):
        if index == 0:
            left, right = points[0], points[1]
        elif index == last:
            left, right = points[-2], points[-1]
        else:
            left, right = points[index - 1], points[index + 1]
        span = right[0] - left[0]
        if abs(span) < 1e-15:
            grades.append(0.0)
        else:
            grades.append((right[3] - left[3]) / span)
    ch = float(chainage)
    if ch <= points[0][0]:
        return grades[0]
    if ch >= points[-1][0]:
        return grades[-1]
    for index in range(last):
        if points[index][0] <= ch <= points[index + 1][0]:
            span = points[index + 1][0] - points[index][0]
            t = 0.0 if abs(span) < 1e-15 else (ch - points[index][0]) / span
            return grades[index] + (grades[index + 1] - grades[index]) * t
    return grades[-1]


def query_chainage(bundle: Dict[str, Any], chainage: float) -> Dict[str, float]:
    """Section 1 — design chainage → centreline and edge E / N / level."""
    points = bundle["points"]
    cross = bundle["crossfall"]
    des = a2.design_at_chainage(points, chainage, cross)
    edges = a2.edge_en_at_chainage(bundle["rows"], chainage, cross)
    des["grade"] = longitudinal_grade_at(points, chainage)
    des["left_easting"] = edges["left_easting"]
    des["left_northing"] = edges["left_northing"]
    des["right_easting"] = edges["right_easting"]
    des["right_northing"] = edges["right_northing"]
    return des


def _offset_side(offset: float) -> str:
    """Same side words Alignment(2) prints beside Offset (O/S)."""
    shown = round(float(offset), 3)
    if shown < 0:
        return "left (−)"
    if shown > 0:
        return "right (+)"
    return "on line"


def _edge_points(bundle: Dict[str, Any], side: str) -> List[AlignPoint]:
    """Edge polyline in the same (chainage, E, N, level) order as the centreline."""
    return [
        (
            row["chainage"],
            row[f"{side}_easting"],
            row[f"{side}_northing"],
            row[f"{side}_level"],
        )
        for row in bundle["rows"]
    ]


def _edge_compare(
    bundle: Dict[str, Any],
    side: str,
    northing: float,
    easting: float,
    level: float,
) -> Dict[str, float]:
    """Survey versus one edge with the same ``survey_vs_design`` as SOP.

    Design E / N / level are the point that function hits on the edge.
    Design O/S is the offset the same function returns for that point
    against the centreline — the O/S Alignment(2) already uses.
    """
    hit = a2.survey_vs_design(
        _edge_points(bundle, side), northing, easting, level
    )
    design_offset = a2.survey_vs_design(
        bundle["points"],
        hit["design_northing"],
        hit["design_easting"],
        hit["design_level"],
    )["offset"]
    return {
        "chainage": hit["chainage"],
        "offset": hit["offset"],
        "level_diff": hit["level_diff"],
        "design_easting": hit["design_easting"],
        "design_northing": hit["design_northing"],
        "design_level": hit["design_level"],
        "design_offset": design_offset,
    }


def query_survey(
    bundle: Dict[str, Any], northing: float, easting: float, level: float
) -> Dict[str, Any]:
    """Section 2 — survey N / E / level versus SOP, LHS, and RHS.

    The top-level keys are the centreline ``survey_vs_design`` result.
    ``lhs`` and ``rhs`` are that same comparison against each edge.
    """
    sop = a2.survey_vs_design(bundle["points"], northing, easting, level)
    out: Dict[str, Any] = dict(sop)
    out["lhs"] = _edge_compare(bundle, "lhs", northing, easting, level)
    out["rhs"] = _edge_compare(bundle, "rhs", northing, easting, level)
    return out


def format_chainage_result(bundle: Dict[str, Any], chainage: float) -> str:
    """Same result lines as Alignment(2) section 1, including PR #113."""
    des = query_chainage(bundle, chainage)
    lines = [
        f"◆ Easting: {des['easting']:.3f}",
        f"◆ Northing: {des['northing']:.3f}",
        f"◆ Level: {des['level']:.4f}",
    ]
    fall_pct = des["grade"] * 100.0
    if abs(fall_pct) < 0.005:
        fall_pct = 0.0
    lines.append(f"◆ Longitudinal fall: {fall_pct:.2f}%")
    lines.append(f"◆ LHS E: {des['left_easting']:.3f}")
    lines.append(f"◆ LHS N: {des['left_northing']:.3f}")
    lines.append(
        f"◆ LHS Lv: {des['left_level']:.4f}  (fall {des['left_fall']:.2f}%)"
    )
    lines.append(f"◆ RHS E: {des['right_easting']:.3f}")
    lines.append(f"◆ RHS N: {des['right_northing']:.3f}")
    lines.append(
        f"◆ RHS Lv: {des['right_level']:.4f}  (fall {des['right_fall']:.2f}%)"
    )
    return "\n".join(lines)


def _signed(value: float, digits: int) -> str:
    """Fixed-decimal signed number. A rounded zero stays ``+0``."""
    rounded = round(float(value), digits)
    if rounded == 0:
        rounded = 0.0
    return f"{rounded:+.{digits}f}"


def _format_survey_block(out: Dict[str, float], *, design_offset: Optional[float] = None) -> str:
    """SOP result lines. Edges add the design O/S Alignment(2) already uses."""
    lines = [
        f"◆ Chainage: {out['chainage']:.3f}",
        f"◆ Offset (O/S): {_signed(out['offset'], 3)} m  ({_offset_side(out['offset'])})",
        f"◆ Level diff: {_signed(out['level_diff'], 4)} m",
        f"◆ Design E: {out['design_easting']:.3f}",
        f"◆ Design N: {out['design_northing']:.3f}",
        f"◆ Design Lv: {out['design_level']:.4f}",
    ]
    if design_offset is not None:
        lines.append(
            f"◆ Design O/S: {_signed(design_offset, 3)} m  ({_offset_side(design_offset)})"
        )
    return "\n".join(lines)


def format_survey_result(
    bundle: Dict[str, Any], northing: float, easting: float, level: float
) -> str:
    """SOP comparison, then the same comparison against LHS and RHS."""
    out = query_survey(bundle, northing, easting, level)
    sop = _format_survey_block(out)
    lhs = _format_survey_block(out["lhs"], design_offset=out["lhs"]["design_offset"])
    rhs = _format_survey_block(out["rhs"], design_offset=out["rhs"]["design_offset"])
    return f"SOP\n{sop}\n\nLHS\n{lhs}\n\nRHS\n{rhs}"
