"""Area — triangle mesh from design E / N / Lv, then query level difference.

A design Excel lists every mesh vertex as easting, northing, and level
(headers E / N / Lv or easting / northing / level). After import, every
worksheet name is listed so the user can pick which sheet supplies those
points. The mesh is a Delaunay triangulation of the chosen sheet's plan
points. A query (E, N, Lv) that sits inside a triangle gets the barycentric
interpolation of the three vertex levels. Level difference is query Lv minus
that mesh Lv.

A query outside every triangle is reported as outside the mesh. The mesh
level is not invented for those points.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

MeshPoint = Tuple[float, float, float]  # easting, northing, level
Triangle = Tuple[int, int, int]

_EASTING_ALIASES = frozenset({"e", "easting", "east"})
_NORTHING_ALIASES = frozenset({"n", "northing", "north"})
_LEVEL_ALIASES = frozenset({"lv", "level", "rl", "elevation", "elev"})

OUTSIDE_MESH = "Outside mesh"
_EPS = 1e-12
_BARY_EPS = 1e-9

BULK_HEADERS = (
    "Easting",
    "Northing",
    "Level",
    "Mesh Lv",
    "Level diff",
    "Status",
)


def _norm_header(text: Any) -> str:
    return (
        str(text or "")
        .strip()
        .lower()
        .replace(" ", "")
        .replace("_", "")
        .replace("(", "")
        .replace(")", "")
        .replace("/", "")
        .replace(".", "")
    )


def _header_field(text: Any) -> Optional[str]:
    key = _norm_header(text)
    if key in _EASTING_ALIASES:
        return "easting"
    if key in _NORTHING_ALIASES:
        return "northing"
    if key in _LEVEL_ALIASES:
        return "level"
    return None


def _cell_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if number != number:
            return None
        return number
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _load_workbook_sheets(path: Path) -> Dict[str, List[List[Any]]]:
    """Return {sheet_name: rows} for .xlsx/.xlsm/.xls."""
    path = Path(path)
    suffix = path.suffix.lower()
    sheets: Dict[str, List[List[Any]]] = {}
    if suffix in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError as exc:
            raise ImportError(
                "openpyxl is required to read .xlsx/.xlsm (pip install openpyxl)"
            ) from exc
        wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
        try:
            for name in wb.sheetnames:
                ws = wb[name]
                sheets[name] = [list(row) for row in ws.iter_rows(values_only=True)]
        finally:
            wb.close()
        return sheets
    if suffix == ".xls":
        try:
            import xlrd
        except ImportError as exc:
            raise ImportError(
                "xlrd is required to read .xls (pip install xlrd)"
            ) from exc
        wb = xlrd.open_workbook(str(path))
        for name in wb.sheet_names():
            sh = wb.sheet_by_name(name)
            sheets[name] = [
                [sh.cell_value(r, c) for c in range(sh.ncols)]
                for r in range(sh.nrows)
            ]
        return sheets
    raise ValueError(
        f"Unsupported file type '{suffix or path.name}'. Use .xlsm, .xlsx, or .xls"
    )


def _locate_enl_header(
    rows: Sequence[Sequence[Any]],
) -> Optional[Tuple[int, Dict[str, int]]]:
    limit = min(len(rows), 40)
    for index in range(limit):
        mapping: Dict[str, int] = {}
        for col, cell in enumerate(rows[index] or ()):
            field = _header_field(cell)
            if field and field not in mapping:
                mapping[field] = col
        if all(key in mapping for key in ("easting", "northing", "level")):
            return index, mapping
    return None


def _parse_enl_rows(
    rows: Sequence[Sequence[Any]],
    header_at: int,
    columns: Dict[str, int],
) -> List[MeshPoint]:
    points: List[MeshPoint] = []
    for raw in rows[header_at + 1 :]:
        if not raw or all(cell is None or cell == "" for cell in raw):
            continue
        east = _cell_float(raw[columns["easting"]] if columns["easting"] < len(raw) else None)
        north = _cell_float(
            raw[columns["northing"]] if columns["northing"] < len(raw) else None
        )
        level = _cell_float(raw[columns["level"]] if columns["level"] < len(raw) else None)
        if east is None and north is None and level is None:
            continue
        if None in (east, north, level):
            continue
        points.append((float(east), float(north), float(level)))
    return points


def list_workbook_sheet_names(path: str | Path) -> List[str]:
    """Return every worksheet name in workbook order."""
    return list(_load_workbook_sheets(Path(path)).keys())


def _points_from_sheet_rows(
    rows: Sequence[Sequence[Any]], sheet_name: str
) -> List[MeshPoint]:
    located = _locate_enl_header(rows)
    if located is None:
        raise ValueError(
            f"Sheet '{sheet_name}' has no usable E / N / Lv points"
        )
    header_at, columns = located
    points = _parse_enl_rows(rows, header_at, columns)
    if not points:
        raise ValueError(
            f"Sheet '{sheet_name}' has no usable E / N / Lv points"
        )
    return points


def parse_enl_sheet(path: str | Path, sheet_name: str) -> List[MeshPoint]:
    """Read E / N / Lv points from one named worksheet."""
    sheets = _load_workbook_sheets(Path(path))
    if sheet_name not in sheets:
        raise ValueError(f"Sheet '{sheet_name}' was not found")
    return _points_from_sheet_rows(sheets[sheet_name], sheet_name)


def first_meshable_sheet(path: str | Path) -> Optional[str]:
    """First sheet that can build a triangle mesh, or None."""
    sheets = _load_workbook_sheets(Path(path))
    for name, rows in sheets.items():
        try:
            points = _points_from_sheet_rows(rows, name)
            build_mesh(points)
        except ValueError:
            continue
        return name
    return None


def parse_enl_workbook(path: str | Path) -> List[MeshPoint]:
    """Read E / N / Lv rows from the first sheet that has usable points."""
    sheets = _load_workbook_sheets(Path(path))
    for name, rows in sheets.items():
        try:
            return _points_from_sheet_rows(rows, name)
        except ValueError:
            continue
    raise ValueError(
        "No E / N / Lv header row "
        "(E, N, Lv or easting, northing, level)"
    )


def _orient(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _in_circumcircle(
    ax: float,
    ay: float,
    bx: float,
    by: float,
    cx: float,
    cy: float,
    px: float,
    py: float,
) -> bool:
    """True when P lies inside the circumcircle of triangle ABC (CCW)."""
    adx, ady = ax - px, ay - py
    bdx, bdy = bx - px, by - py
    cdx, cdy = cx - px, cy - py
    det = (
        (adx * adx + ady * ady) * (bdx * cdy - cdx * bdy)
        - (bdx * bdx + bdy * bdy) * (adx * cdy - cdx * ady)
        + (cdx * cdx + cdy * cdy) * (adx * bdy - bdx * ady)
    )
    return det > _EPS


def _unique_plan_points(points: Sequence[MeshPoint]) -> List[MeshPoint]:
    """Keep the last level when two rows share the same easting and northing."""
    seen: Dict[Tuple[float, float], int] = {}
    unique: List[MeshPoint] = []
    for east, north, level in points:
        key = (round(east, 9), round(north, 9))
        if key in seen:
            unique[seen[key]] = (east, north, level)
        else:
            seen[key] = len(unique)
            unique.append((east, north, level))
    return unique


def delaunay_triangles(points: Sequence[MeshPoint]) -> List[Triangle]:
    """Bowyer–Watson Delaunay triangulation of plan (E, N) points.

    Coordinates are shifted to a local origin so Hong Kong grid values stay
    numerically stable. Returns triangles as index triples into ``points``.
    """
    n = len(points)
    if n < 3:
        raise ValueError("Need at least 3 design points to build a mesh")

    origin_e = min(p[0] for p in points)
    origin_n = min(p[1] for p in points)
    local = [(p[0] - origin_e, p[1] - origin_n) for p in points]

    min_x = min(p[0] for p in local)
    max_x = max(p[0] for p in local)
    min_y = min(p[1] for p in local)
    max_y = max(p[1] for p in local)
    dx = max(max_x - min_x, 1.0)
    dy = max(max_y - min_y, 1.0)
    delta = max(dx, dy) * 20.0
    mid_x = 0.5 * (min_x + max_x)
    mid_y = 0.5 * (min_y + max_y)
    # Super-triangle vertices sit after the real points.
    verts: List[Tuple[float, float]] = list(local) + [
        (mid_x - 2.0 * delta, mid_y - delta),
        (mid_x, mid_y + 2.0 * delta),
        (mid_x + 2.0 * delta, mid_y - delta),
    ]
    triangles: List[Triangle] = [(n, n + 1, n + 2)]

    def _ccw(tri: Triangle) -> Triangle:
        i, j, k = tri
        if _orient(verts[i][0], verts[i][1], verts[j][0], verts[j][1], verts[k][0], verts[k][1]) < 0:
            return (i, k, j)
        return tri

    triangles = [_ccw(triangles[0])]

    for pi in range(n):
        px, py = verts[pi]
        bad: List[Triangle] = []
        for tri in triangles:
            i, j, k = tri
            if _in_circumcircle(
                verts[i][0],
                verts[i][1],
                verts[j][0],
                verts[j][1],
                verts[k][0],
                verts[k][1],
                px,
                py,
            ):
                bad.append(tri)
        edge_count: Dict[Tuple[int, int], int] = {}
        for i, j, k in bad:
            for a, b in ((i, j), (j, k), (k, i)):
                edge = (a, b) if a < b else (b, a)
                edge_count[edge] = edge_count.get(edge, 0) + 1
        triangles = [tri for tri in triangles if tri not in bad]
        for (a, b), count in edge_count.items():
            if count != 1:
                continue
            triangles.append(_ccw((a, b, pi)))

    kept: List[Triangle] = []
    for i, j, k in triangles:
        if i >= n or j >= n or k >= n:
            continue
        area = abs(
            _orient(
                local[i][0],
                local[i][1],
                local[j][0],
                local[j][1],
                local[k][0],
                local[k][1],
            )
        )
        if area <= _EPS:
            continue
        kept.append((i, j, k))
    if not kept:
        raise ValueError("Design points are collinear; cannot build a triangle mesh")
    return kept


def build_mesh(points: Sequence[MeshPoint]) -> Dict[str, Any]:
    """Build a queryable mesh from design E / N / Lv rows."""
    unique = _unique_plan_points(points)
    if len(unique) < 3:
        raise ValueError("Need at least 3 design points with E, N, and Lv")
    triangles = delaunay_triangles(unique)
    origin_e = min(p[0] for p in unique)
    origin_n = min(p[1] for p in unique)
    local = [(p[0] - origin_e, p[1] - origin_n) for p in unique]
    return {
        "points": unique,
        "triangles": triangles,
        "origin_e": origin_e,
        "origin_n": origin_n,
        "local": local,
        "meta": {
            "count": len(unique),
            "triangles": len(triangles),
        },
    }


def _barycentric(
    px: float,
    py: float,
    ax: float,
    ay: float,
    bx: float,
    by: float,
    cx: float,
    cy: float,
) -> Optional[Tuple[float, float, float]]:
    denom = _orient(ax, ay, bx, by, cx, cy)
    if abs(denom) <= _EPS:
        return None
    w_a = _orient(px, py, bx, by, cx, cy) / denom
    w_b = _orient(ax, ay, px, py, cx, cy) / denom
    w_c = _orient(ax, ay, bx, by, px, py) / denom
    if w_a >= -_BARY_EPS and w_b >= -_BARY_EPS and w_c >= -_BARY_EPS:
        # Clamp tiny negatives from rounding so a point on an edge stays on the mesh.
        w_a = max(w_a, 0.0)
        w_b = max(w_b, 0.0)
        w_c = max(w_c, 0.0)
        total = w_a + w_b + w_c
        if total <= _EPS:
            return None
        return (w_a / total, w_b / total, w_c / total)
    return None


def interpolate_mesh_level(
    mesh: Dict[str, Any], easting: float, northing: float
) -> Optional[float]:
    """Mesh Lv at (E, N), or None when the point is outside every triangle."""
    local = mesh["local"]
    points = mesh["points"]
    px = float(easting) - float(mesh["origin_e"])
    py = float(northing) - float(mesh["origin_n"])
    for i, j, k in mesh["triangles"]:
        weights = _barycentric(
            px,
            py,
            local[i][0],
            local[i][1],
            local[j][0],
            local[j][1],
            local[k][0],
            local[k][1],
        )
        if weights is None:
            continue
        w_a, w_b, w_c = weights
        return w_a * points[i][2] + w_b * points[j][2] + w_c * points[k][2]
    return None


def query_point(
    mesh: Dict[str, Any], easting: float, northing: float, level: float
) -> Dict[str, Any]:
    """Mesh Lv and level diff for one query point.

    ``inside`` is False when the query E / N sits outside the mesh. In that
    case ``mesh_level`` and ``level_diff`` are None.
    """
    mesh_level = interpolate_mesh_level(mesh, easting, northing)
    if mesh_level is None:
        return {
            "easting": float(easting),
            "northing": float(northing),
            "level": float(level),
            "inside": False,
            "mesh_level": None,
            "level_diff": None,
            "status": OUTSIDE_MESH,
        }
    query_lv = float(level)
    return {
        "easting": float(easting),
        "northing": float(northing),
        "level": query_lv,
        "inside": True,
        "mesh_level": mesh_level,
        "level_diff": query_lv - mesh_level,
        "status": "Inside mesh",
    }


def _signed(value: float, decimals: int) -> str:
    return f"{value:+.{decimals}f}"


def format_query_result(result: Dict[str, Any]) -> str:
    """English result lines for the manual calculate action."""
    if not result.get("inside"):
        return (
            "◆ Point is outside the mesh\n"
            "◆ Mesh Lv: —\n"
            "◆ Level diff: —"
        )
    return (
        f"◆ Mesh Lv: {result['mesh_level']:.4f}\n"
        f"◆ Level diff: {_signed(result['level_diff'], 4)}"
    )


def load_design_mesh(
    path: str | Path, sheet_name: Optional[str] = None
) -> Dict[str, Any]:
    """Import a design Excel and build the triangle mesh.

    When ``sheet_name`` is given, only that worksheet supplies E / N / Lv
    points. Otherwise the first sheet with usable points is used.
    """
    if sheet_name is None:
        points = parse_enl_workbook(path)
    else:
        points = parse_enl_sheet(path, sheet_name)
    mesh = build_mesh(points)
    mesh["source"] = str(path)
    if sheet_name is not None:
        mesh["sheet"] = sheet_name
    return mesh


def parse_bulk_points(path: str | Path) -> List[Dict[str, Any]]:
    """Read bulk query rows. Incomplete rows are kept with an error status."""
    sheets = _load_workbook_sheets(Path(path))
    for rows in sheets.values():
        located = _locate_enl_header(rows)
        if located is None:
            continue
        header_at, columns = located
        parsed: List[Dict[str, Any]] = []
        excel_row = header_at + 2  # 1-based sheet row of the first data line
        for raw in rows[header_at + 1 :]:
            row_no = excel_row
            excel_row += 1
            if not raw or all(cell is None or cell == "" for cell in raw):
                continue
            east = _cell_float(
                raw[columns["easting"]] if columns["easting"] < len(raw) else None
            )
            north = _cell_float(
                raw[columns["northing"]] if columns["northing"] < len(raw) else None
            )
            level = _cell_float(
                raw[columns["level"]] if columns["level"] < len(raw) else None
            )
            if east is None and north is None and level is None:
                continue
            item: Dict[str, Any] = {
                "row": row_no,
                "easting": east,
                "northing": north,
                "level": level,
            }
            if None in (east, north, level):
                item["error"] = "Need E, N, and Lv"
            parsed.append(item)
        if parsed:
            return parsed
    raise ValueError(
        "No E / N / Lv header row "
        "(E, N, Lv or easting, northing, level)"
    )


def compute_bulk(mesh: Dict[str, Any], rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compute mesh Lv and level diff for every bulk row."""
    if not mesh or not mesh.get("triangles"):
        raise ValueError("Import a design Excel first")
    results: List[Dict[str, Any]] = []
    for item in rows:
        out = dict(item)
        if item.get("error") or None in (
            item.get("easting"),
            item.get("northing"),
            item.get("level"),
        ):
            out["inside"] = False
            out["mesh_level"] = None
            out["level_diff"] = None
            out["status"] = item.get("error") or "Need E, N, and Lv"
            results.append(out)
            continue
        query = query_point(
            mesh, float(item["easting"]), float(item["northing"]), float(item["level"])
        )
        out.update(query)
        results.append(out)
    return results


def bulk_table_lines(results: Sequence[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Dialog table rows for a computed bulk sheet."""
    lines: List[Dict[str, str]] = []
    for index, item in enumerate(results, start=1):
        east = item.get("easting")
        north = item.get("northing")
        level = item.get("level")
        mesh_lv = item.get("mesh_level")
        diff = item.get("level_diff")
        lines.append(
            {
                "point": str(index),
                "easting": "" if east is None else f"{float(east):.3f}",
                "northing": "" if north is None else f"{float(north):.3f}",
                "level": "" if level is None else f"{float(level):.4f}",
                "mesh_level": "" if mesh_lv is None else f"{float(mesh_lv):.4f}",
                "level_diff": "" if diff is None else _signed(float(diff), 4),
                "status": str(item.get("status") or ""),
            }
        )
    return lines


def save_bulk_workbook(results: Sequence[Dict[str, Any]], path: str | Path) -> Path:
    """Write computed bulk results to an .xlsx workbook."""
    try:
        import openpyxl
    except ImportError as exc:
        raise ImportError(
            "openpyxl is required to write .xlsx (pip install openpyxl)"
        ) from exc
    path = Path(path)
    if path.suffix.lower() not in (".xlsx", ".xlsm"):
        path = path.with_suffix(".xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Area"
    ws.append(list(BULK_HEADERS))
    for item in results:
        mesh_lv = item.get("mesh_level")
        diff = item.get("level_diff")
        ws.append(
            [
                item.get("easting"),
                item.get("northing"),
                item.get("level"),
                None if mesh_lv is None else float(mesh_lv),
                None if diff is None else float(diff),
                item.get("status") or "",
            ]
        )
    wb.save(path)
    wb.close()
    return path
