#!/usr/bin/env python3
"""Area builds a triangle mesh from design E / N / Lv and queries level diff.

Run: python test_area_mesh.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import area_mesh as am

# Square 10 m × 10 m. SW=10, SE=12, NW=14, NE=16 so the centre is 13.
_DESIGN = [
    (0.0, 0.0, 10.0),
    (10.0, 0.0, 12.0),
    (0.0, 10.0, 14.0),
    (10.0, 10.0, 16.0),
]


def _write_book(path: Path, headers, rows) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(list(headers))
    for row in rows:
        ws.append(list(row))
    wb.save(path)
    wb.close()


def main() -> int:
    failures = []

    def check(name, cond, detail=""):
        if cond:
            print(f"OK  {name}")
        else:
            failures.append(name)
            print(f"FAIL {name} {detail}", file=sys.stderr)

    mesh = am.build_mesh(_DESIGN)
    check("four vertices", mesh["meta"]["count"] == 4, repr(mesh["meta"]))
    check("two triangles", mesh["meta"]["triangles"] == 2, repr(mesh["meta"]))

    centre = am.query_point(mesh, 5.0, 5.0, 13.5)
    check("centre inside", centre["inside"] is True, repr(centre))
    check(
        "centre mesh Lv",
        abs(centre["mesh_level"] - 13.0) < 1e-9,
        repr(centre["mesh_level"]),
    )
    check(
        "centre level diff is query minus mesh",
        abs(centre["level_diff"] - 0.5) < 1e-9,
        repr(centre["level_diff"]),
    )
    text = am.format_query_result(centre)
    check("result mesh Lv line", "◆ Mesh Lv: 13.0000" in text, text)
    check("result level diff line", "◆ Level diff: +0.5000" in text, text)

    corner = am.query_point(mesh, 0.0, 0.0, 10.2)
    check("corner inside", corner["inside"] is True, repr(corner))
    check(
        "corner mesh Lv",
        abs(corner["mesh_level"] - 10.0) < 1e-9,
        repr(corner["mesh_level"]),
    )

    outside = am.query_point(mesh, 20.0, 20.0, 18.0)
    check("outside flag", outside["inside"] is False, repr(outside))
    check("outside mesh Lv blank", outside["mesh_level"] is None, repr(outside))
    check("outside level diff blank", outside["level_diff"] is None, repr(outside))
    out_text = am.format_query_result(outside)
    check("outside says so", "outside the mesh" in out_text.lower(), out_text)
    check("outside does not invent a level", "18." not in out_text, out_text)

    with tempfile.TemporaryDirectory() as tmp:
        design = Path(tmp) / "design.xlsx"
        _write_book(design, ("E", "N", "Lv"), _DESIGN)
        loaded = am.load_design_mesh(design)
        check("E N Lv headers", loaded["meta"]["count"] == 4, repr(loaded["meta"]))

        named = Path(tmp) / "named.xlsx"
        _write_book(
            named,
            ("Easting", "Northing", "Level"),
            _DESIGN,
        )
        named_mesh = am.load_design_mesh(named)
        named_q = am.query_point(named_mesh, 5.0, 5.0, 13.0)
        check(
            "easting northing level headers",
            abs(named_q["mesh_level"] - 13.0) < 1e-9,
            repr(named_q),
        )

        bulk = Path(tmp) / "bulk.xlsx"
        _write_book(
            bulk,
            ("E", "N", "Lv"),
            [
                (5.0, 5.0, 13.5),
                (0.0, 0.0, 10.0),
                (20.0, 20.0, 18.0),
            ],
        )
        rows = am.parse_bulk_points(bulk)
        check("bulk row count", len(rows) == 3, repr(rows))
        results = am.compute_bulk(loaded, rows)
        check("bulk inside first", results[0]["inside"] is True, repr(results[0]))
        check(
            "bulk first diff",
            abs(results[0]["level_diff"] - 0.5) < 1e-9,
            repr(results[0]),
        )
        check("bulk outside last", results[2]["inside"] is False, repr(results[2]))
        check(
            "bulk outside status",
            results[2]["status"] == am.OUTSIDE_MESH,
            repr(results[2]),
        )
        check(
            "bulk outside mesh Lv blank",
            results[2]["mesh_level"] is None,
            repr(results[2]),
        )
        out_path = Path(tmp) / "area_out.xlsx"
        saved = am.save_bulk_workbook(results, out_path)
        check("saved xlsx", saved.exists(), str(saved))
        from openpyxl import load_workbook

        wb = load_workbook(saved, data_only=True)
        ws = wb.active
        headers = [cell.value for cell in next(ws.iter_rows(min_row=1, max_row=1))]
        check("output headers English", headers == list(am.BULK_HEADERS), repr(headers))
        last = [cell.value for cell in next(ws.iter_rows(min_row=4, max_row=4))]
        check("output outside mesh Lv empty", last[3] is None, repr(last))
        check("output outside status", last[5] == am.OUTSIDE_MESH, repr(last))
        wb.close()

        hk = Path(tmp) / "hk.xlsx"
        hk_pts = [
            (833000.0, 840000.0, 10.0),
            (833010.0, 840000.0, 12.0),
            (833000.0, 840010.0, 14.0),
            (833010.0, 840010.0, 16.0),
        ]
        _write_book(hk, ("easting", "northing", "lv"), hk_pts)
        hk_mesh = am.load_design_mesh(hk)
        hk_q = am.query_point(hk_mesh, 833005.0, 840005.0, 13.25)
        check("HK grid centre inside", hk_q["inside"] is True, repr(hk_q))
        check(
            "HK grid centre mesh Lv",
            abs(hk_q["mesh_level"] - 13.0) < 1e-6,
            repr(hk_q["mesh_level"]),
        )

    try:
        am.build_mesh([(0.0, 0.0, 1.0), (1.0, 0.0, 1.0)])
        check("too few points rejected", False)
    except ValueError:
        check("too few points rejected", True)

    if failures:
        print(f"{len(failures)} failed", file=sys.stderr)
        return 1
    print("all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
