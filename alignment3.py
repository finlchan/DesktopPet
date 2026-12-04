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
The bulk sheet runs that same three-line comparison for every survey
point (northing, easting, level; chainage is kept when the sheet has it).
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


# ---------------------------------------------------------------------------
# Bulk survey sheet (大量運算) — same Input → empty Output fill as Alignment(1).
#
# Group row:  INPUT | OUTPUT SOP | OUTPUT LHS | OUTPUT RHS
# Field row:  [chainage] northing easting level |
#             chainage, offset, diff level, design E, design N, design Lv |
#             chainage, offset, diff level, design E, design N, design Lv, design O/S |
#             (RHS matches LHS)
#
# A plain list whose header is only those survey fields is upgraded in
# place: a group row is inserted and the output columns are added.
# Chainage, when present, is stored for the user and is not an input to
# the comparison. Every row calls ``query_survey`` (SOP, LHS, and RHS).
# ---------------------------------------------------------------------------

_BATCH_SOP_FIELDS: Tuple[str, ...] = (
    "chainage",
    "offset",
    "level_diff",
    "design_easting",
    "design_northing",
    "design_level",
)
_BATCH_EDGE_FIELDS: Tuple[str, ...] = _BATCH_SOP_FIELDS + ("design_offset",)

_BATCH_INPUT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "northing": ("northing", "surveynorthing", "surveyn"),
    "easting": ("easting", "surveyeasting", "surveye"),
    "level": ("level", "lv", "rl", "surveylevel", "surveylv", "surveyrl"),
    "chainage": ("chainage", "chanage", "ch"),
}
_BATCH_OUTPUT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "chainage": ("chainage", "ch"),
    "offset": ("offset", "os"),
    "level_diff": ("difflevel", "leveldiff", "dlevel", "deltalevel"),
    "design_easting": ("designe", "designeasting"),
    "design_northing": ("designn", "designnorthing"),
    "design_level": ("designlv", "designlevel"),
    "design_offset": ("designos", "designoffset"),
}
_BATCH_GROUP_KIND: Dict[str, str] = {
    "input": "input",
    "outputsop": "sop",
    "sop": "sop",
    "outputlhs": "lhs",
    "lhs": "lhs",
    "outputrhs": "rhs",
    "rhs": "rhs",
}
_BATCH_FIELD_TITLES: Dict[str, str] = {
    "chainage": "chainage",
    "offset": "offset",
    "level_diff": "diff level",
    "design_easting": "design E",
    "design_northing": "design N",
    "design_level": "design Lv",
    "design_offset": "design O/S",
}
_BATCH_GROUPS: Tuple[Tuple[str, Tuple[str, ...], str], ...] = (
    ("sop", _BATCH_SOP_FIELDS, "OUTPUT SOP"),
    ("lhs", _BATCH_EDGE_FIELDS, "OUTPUT LHS"),
    ("rhs", _BATCH_EDGE_FIELDS, "OUTPUT RHS"),
)

BATCH_LINE_KEYS: Tuple[str, ...] = (
    "point",
    "given_chainage",
    "northing",
    "easting",
    "level",
    "line",
    "chainage",
    "offset",
    "level_diff",
    "design_easting",
    "design_northing",
    "design_level",
    "design_offset",
)
BATCH_LINE_HEADERS: Tuple[str, ...] = (
    "#",
    "Given ch",
    "Northing",
    "Easting",
    "Level",
    "Line",
    "Chainage",
    "O/S",
    "Level diff",
    "Design E",
    "Design N",
    "Design Lv",
    "Design O/S",
)

_BATCH_UNRECOGNIZED = (
    "Batch sheet not recognized. Need INPUT / OUTPUT SOP / OUTPUT LHS / "
    "OUTPUT RHS with northing, easting, and level "
    "(chainage is kept when that column is present), "
    "or a header row of just those survey fields."
)


def _batch_field_key(text: Any, aliases: Dict[str, Tuple[str, ...]]) -> Optional[str]:
    norm = a2._norm_header(text)
    if not norm:
        return None
    for key, names in aliases.items():
        if norm in names:
            return key
    return None


def _batch_cell_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def _batch_scan_limit(ws: Any) -> Tuple[int, int]:
    last_row = min(max(getattr(ws, "max_row", 0) or 0, 1), 30)
    last_col = min(max(getattr(ws, "max_column", 0) or 0, 1), 48)
    return last_row, last_col


def _find_batch_groups(ws: Any) -> Optional[Tuple[int, Dict[str, int]]]:
    """Return (group row, kind → first column) when SOP, LHS, and RHS are labeled."""
    last_row, last_col = _batch_scan_limit(ws)
    for row in range(1, last_row + 1):
        kinds: Dict[str, int] = {}
        for col in range(1, last_col + 1):
            kind = _BATCH_GROUP_KIND.get(a2._norm_header(ws.cell(row, col).value))
            if kind and kind not in kinds:
                kinds[kind] = col
        if {"input", "sop", "lhs", "rhs"} <= set(kinds):
            return row, kinds
    return None


def _map_batch_span(
    ws: Any,
    field_row: int,
    start: int,
    end: int,
    aliases: Dict[str, Tuple[str, ...]],
    required: Sequence[str],
    label: str,
) -> Dict[str, int]:
    found: Dict[str, int] = {}
    for col in range(start, end + 1):
        key = _batch_field_key(ws.cell(field_row, col).value, aliases)
        if key and key not in found:
            found[key] = col
    missing = [key for key in required if key not in found]
    if missing:
        names = ", ".join(_BATCH_FIELD_TITLES.get(key, key) for key in missing)
        raise ValueError(f"{label} is missing {names}. {_BATCH_UNRECOGNIZED}")
    return found


def _layout_from_groups(ws: Any, group_row: int, kinds: Dict[str, int]) -> Dict[str, Any]:
    ordered = sorted(kinds.items(), key=lambda item: item[1])
    _, last_col = _batch_scan_limit(ws)
    spans: Dict[str, Tuple[int, int]] = {}
    for index, (kind, col) in enumerate(ordered):
        end = ordered[index + 1][1] - 1 if index + 1 < len(ordered) else last_col
        spans[kind] = (col, max(col, end))
    field_row = group_row + 1
    # Survey fields may sit to the left of the INPUT label (chainage in
    # column A, label on northing). Stop at the previous group, if any.
    input_col = kinds["input"]
    earlier = [col for col in kinds.values() if col < input_col]
    input_start = (max(earlier) + 1) if earlier else 1
    inputs = _map_batch_span(
        ws,
        field_row,
        input_start,
        spans["input"][1],
        _BATCH_INPUT_ALIASES,
        ("northing", "easting", "level"),
        "INPUT",
    )
    groups: Dict[str, Dict[str, int]] = {}
    for kind, fields, title in _BATCH_GROUPS:
        groups[kind] = _map_batch_span(
            ws,
            field_row,
            spans[kind][0],
            spans[kind][1],
            _BATCH_OUTPUT_ALIASES,
            fields,
            title,
        )
    return {
        "group_row": group_row,
        "data_start": field_row + 1,
        "northing": inputs["northing"],
        "easting": inputs["easting"],
        "level": inputs["level"],
        "chainage_in": inputs.get("chainage"),
        "sop": groups["sop"],
        "lhs": groups["lhs"],
        "rhs": groups["rhs"],
    }


def _find_plain_survey_header(ws: Any) -> Optional[Tuple[int, Dict[str, int], int]]:
    """A header row whose only labels are survey fields, including the three required."""
    last_row, last_col = _batch_scan_limit(ws)
    allowed = {name for names in _BATCH_INPUT_ALIASES.values() for name in names}
    for row in range(1, last_row + 1):
        found: Dict[str, int] = {}
        other = False
        last_used = 0
        for col in range(1, last_col + 1):
            value = ws.cell(row, col).value
            if _batch_cell_empty(value):
                continue
            norm = a2._norm_header(value)
            key = _batch_field_key(value, _BATCH_INPUT_ALIASES)
            if key is None or key in found or norm not in allowed:
                other = True
                break
            found[key] = col
            last_used = max(last_used, col)
        if other or not found:
            continue
        if all(key in found for key in ("northing", "easting", "level")):
            return row, found, last_used
    return None


def _upgrade_plain_survey_sheet(
    ws: Any, header_row: int, found: Dict[str, int], last_col: int
) -> Dict[str, Any]:
    """Insert the group row and append SOP / LHS / RHS output columns."""
    ws.insert_rows(header_row)
    field_row = header_row + 1
    ws.cell(header_row, min(found.values())).value = "INPUT"
    col = last_col + 1
    groups: Dict[str, Dict[str, int]] = {}
    for kind, fields, title in _BATCH_GROUPS:
        ws.cell(header_row, col).value = title
        mapping: Dict[str, int] = {}
        for field in fields:
            ws.cell(field_row, col).value = _BATCH_FIELD_TITLES[field]
            mapping[field] = col
            col += 1
        groups[kind] = mapping
    return {
        "group_row": header_row,
        "data_start": field_row + 1,
        "northing": found["northing"],
        "easting": found["easting"],
        "level": found["level"],
        "chainage_in": found.get("chainage"),
        "sop": groups["sop"],
        "lhs": groups["lhs"],
        "rhs": groups["rhs"],
    }


def _prepare_survey_batch_sheet(ws: Any) -> Dict[str, Any]:
    found = _find_batch_groups(ws)
    if found is not None:
        group_row, kinds = found
        return _layout_from_groups(ws, group_row, kinds)
    plain = _find_plain_survey_header(ws)
    if plain is not None:
        header_row, columns, last_col = plain
        return _upgrade_plain_survey_sheet(ws, header_row, columns, last_col)
    raise ValueError(_BATCH_UNRECOGNIZED)


def load_survey_batch_workbook(path: str | Path) -> Tuple[Any, Any, Dict[str, Any]]:
    """Load an Alignment(3) survey batch workbook.

    Returns ``(workbook, sheet, layout)``. A plain northing / easting / level
    list is upgraded in memory (output columns added). ``.xlsx`` / ``.xlsm`` only.
    """
    try:
        import openpyxl
    except ImportError as exc:
        raise ImportError(
            "openpyxl is required to read batch .xlsx (pip install openpyxl)"
        ) from exc
    path = Path(path)
    if path.suffix.lower() not in (".xlsx", ".xlsm"):
        raise ValueError("Batch import supports .xlsx / .xlsm only")
    workbook = openpyxl.load_workbook(path)
    sheet = workbook[workbook.sheetnames[0]]
    layout = _prepare_survey_batch_sheet(sheet)
    return workbook, sheet, layout


def _write_batch_group(ws: Any, row: int, columns: Dict[str, int], result: Dict[str, float]) -> None:
    for field, col in columns.items():
        if field not in result:
            continue
        ws.cell(row, col).value = float(result[field])


def fill_survey_batch_sheet(ws: Any, bundle: Dict[str, Any], layout: Dict[str, Any]) -> Dict[str, Any]:
    """Fill empty SOP / LHS / RHS output cells from ``query_survey``.

    Existing output numbers are left unchanged. Blank rows are ignored.
    A row with only some of northing / easting / level counts as an error.
    ``rows`` is one entry per survey point, for the dialog table.
    """
    if not bundle or len(bundle.get("points") or []) < 2:
        raise ValueError("Import an OSCH2_AOut Excel first")
    data_start = int(layout["data_start"])
    max_row = getattr(ws, "max_row", None) or data_start - 1
    filled = 0
    skipped = 0
    errors = 0
    preview: List[Dict[str, Any]] = []
    groups = ("sop", "lhs", "rhs")
    for row in range(data_start, max_row + 1):
        northing = a2._cell_float(ws.cell(row, layout["northing"]).value)
        easting = a2._cell_float(ws.cell(row, layout["easting"]).value)
        level = a2._cell_float(ws.cell(row, layout["level"]).value)
        given = None
        if layout.get("chainage_in"):
            given = a2._cell_float(ws.cell(row, layout["chainage_in"]).value)
        if northing is None and easting is None and level is None and given is None:
            continue
        if None in (northing, easting, level):
            errors += 1
            preview.append(
                {
                    "row": row,
                    "error": f"Row {row}: need northing, easting, and level",
                    "given_chainage": given,
                }
            )
            continue
        pending = [
            name
            for name in groups
            if all(_batch_cell_empty(ws.cell(row, col).value) for col in layout[name].values())
        ]
        try:
            survey = query_survey(bundle, northing, easting, level)
        except ValueError as exc:
            errors += 1
            preview.append(
                {
                    "row": row,
                    "error": f"Row {row}: {exc}",
                    "northing": northing,
                    "easting": easting,
                    "level": level,
                    "given_chainage": given,
                }
            )
            continue
        if not pending:
            skipped += 1
        else:
            blocks = {"sop": survey, "lhs": survey["lhs"], "rhs": survey["rhs"]}
            for name in pending:
                _write_batch_group(ws, row, layout[name], blocks[name])
            filled += 1
        preview.append(
            {
                "row": row,
                "northing": northing,
                "easting": easting,
                "level": level,
                "given_chainage": given,
                "survey": survey,
                "wrote": bool(pending),
            }
        )
    return {
        "filled": filled,
        "skipped": skipped,
        "errors": errors,
        "rows": preview,
    }


def batch_result_lines(preview: Sequence[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Dialog rows: SOP, then LHS, then RHS, for each survey point.

    Digits match ``format_survey_result``. Design O/S is blank on SOP,
    the same way section 2 prints that line only for the edges.
    """
    lines: List[Dict[str, str]] = []
    point_no = 0
    for item in preview:
        point_no += 1
        given = item.get("given_chainage")
        given_text = "" if given is None else f"{float(given):.3f}"
        if item.get("error"):
            blank = {key: "" for key in BATCH_LINE_KEYS}
            blank.update(
                {
                    "point": str(point_no),
                    "given_chainage": given_text,
                    "line": "—",
                    "chainage": str(item["error"]),
                }
            )
            lines.append(blank)
            continue
        survey = item["survey"]
        northing = float(item["northing"])
        easting = float(item["easting"])
        level = float(item["level"])
        for name, block, with_offset in (
            ("SOP", survey, False),
            ("LHS", survey["lhs"], True),
            ("RHS", survey["rhs"], True),
        ):
            lines.append(
                {
                    "point": str(point_no),
                    "given_chainage": given_text if name == "SOP" else "",
                    "northing": f"{northing:.3f}" if name == "SOP" else "",
                    "easting": f"{easting:.3f}" if name == "SOP" else "",
                    "level": f"{level:.4f}" if name == "SOP" else "",
                    "line": name,
                    "chainage": f"{block['chainage']:.3f}",
                    "offset": _signed(block["offset"], 3),
                    "level_diff": _signed(block["level_diff"], 4),
                    "design_easting": f"{block['design_easting']:.3f}",
                    "design_northing": f"{block['design_northing']:.3f}",
                    "design_level": f"{block['design_level']:.4f}",
                    "design_offset": (
                        _signed(block["design_offset"], 3) if with_offset else ""
                    ),
                }
            )
    return lines


def save_survey_batch_workbook(workbook: Any, path: str | Path) -> Path:
    """Save a filled survey batch workbook (.xlsx)."""
    path = Path(path)
    if path.suffix.lower() not in (".xlsx", ".xlsm"):
        path = path.with_suffix(".xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path
