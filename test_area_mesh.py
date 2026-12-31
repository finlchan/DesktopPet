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


def _write_sheets(path: Path, sheets) -> None:
    """Write {sheet_name: (headers or None, rows)} in insertion order."""
    from openpyxl import Workbook

    wb = Workbook()
    first = True
    for name, payload in sheets:
        headers, rows = payload
        if first:
            ws = wb.active
            ws.title = name
            first = False
        else:
            ws = wb.create_sheet(name)
        if headers:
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

        pad_b = [
            (0.0, 0.0, 20.0),
            (10.0, 0.0, 22.0),
            (0.0, 10.0, 24.0),
            (10.0, 10.0, 26.0),
        ]
        multi = Path(tmp) / "multi.xlsx"
        _write_sheets(
            multi,
            [
                ("Notes", (None, [("cover",)])),
                ("Pad A", (("E", "N", "Lv"), _DESIGN)),
                ("Pad B", (("Easting", "Northing", "Level"), pad_b)),
                ("Empty", (("E", "N", "Lv"), [])),
            ],
        )
        names = am.list_workbook_sheet_names(multi)
        check(
            "lists every sheet name",
            names == ["Notes", "Pad A", "Pad B", "Empty"],
            repr(names),
        )
        check(
            "first meshable sheet skips notes",
            am.first_meshable_sheet(multi) == "Pad A",
            repr(am.first_meshable_sheet(multi)),
        )
        pad_a_mesh = am.load_design_mesh(multi, sheet_name="Pad A")
        pad_a_q = am.query_point(pad_a_mesh, 5.0, 5.0, 13.0)
        check(
            "Pad A mesh Lv",
            abs(pad_a_q["mesh_level"] - 13.0) < 1e-9,
            repr(pad_a_q),
        )
        pad_b_mesh = am.load_design_mesh(multi, sheet_name="Pad B")
        pad_b_q = am.query_point(pad_b_mesh, 5.0, 5.0, 23.0)
        check(
            "Pad B mesh Lv",
            abs(pad_b_q["mesh_level"] - 23.0) < 1e-9,
            repr(pad_b_q),
        )
        try:
            am.load_design_mesh(multi, sheet_name="Notes")
            check("notes sheet rejected", False)
        except ValueError as exc:
            check(
                "notes sheet says no usable points",
                "no usable E / N / Lv points" in str(exc),
                str(exc),
            )
        try:
            am.load_design_mesh(multi, sheet_name="Empty")
            check("empty sheet rejected", False)
        except ValueError as exc:
            check(
                "empty sheet says no usable points",
                "no usable E / N / Lv points" in str(exc),
                str(exc),
            )

        dialog_ok = _check_dialog(multi, pad_b, check)
        check("dialog sheet picker", dialog_ok)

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


def _check_dialog(multi: Path, pad_b, check) -> bool:
    """Open Area, import a multi-sheet book, switch sheets, keep calc paths."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    import desktop_pet as dp

    app = QApplication.instance() or QApplication([])
    dialog = dp.AreaCalcDialog()
    try:
        check(
            "sheet box starts empty",
            dialog.sheet_combo.count() == 0 and not dialog.sheet_combo.isEnabled(),
        )
        mesh = dialog.load_design(multi, seed_inputs=True)
        listed = [
            dialog.sheet_combo.itemText(i) for i in range(dialog.sheet_combo.count())
        ]
        check(
            "dialog lists every sheet",
            listed == ["Notes", "Pad A", "Pad B", "Empty"],
            repr(listed),
        )
        check(
            "dialog starts on first meshable sheet",
            dialog.sheet_combo.currentText() == "Pad A",
            dialog.sheet_combo.currentText(),
        )
        check("dialog Pad A triangles", mesh["meta"]["triangles"] == 2, repr(mesh["meta"]))

        dialog.e_in.setValue(5.0)
        dialog.n_in.setValue(5.0)
        dialog.lv_in.setValue(13.5)
        single = dialog.calculate_query()
        check(
            "single calc uses Pad A",
            abs(single["mesh_level"] - 13.0) < 1e-9,
            repr(single),
        )

        dialog.choose_sheet("Pad B")
        check("dialog mesh switched to Pad B", dialog._mesh is not None)
        check(
            "Pad B status names the sheet",
            "Pad B" in dialog.status.text(),
            dialog.status.text(),
        )
        dialog.e_in.setValue(5.0)
        dialog.n_in.setValue(5.0)
        dialog.lv_in.setValue(23.5)
        switched = dialog.calculate_query()
        check(
            "single calc uses Pad B",
            abs(switched["mesh_level"] - 23.0) < 1e-9,
            repr(switched),
        )

        bulk = Path(multi).with_name("bulk_dialog.xlsx")
        _write_book(
            bulk,
            ("E", "N", "Lv"),
            [(5.0, 5.0, 23.5), (0.0, 0.0, 20.0)],
        )
        dialog.load_bulk(bulk)
        results = dialog.compute_bulk()
        check("bulk still computes", len(results) == 2, repr(results))
        check(
            "bulk uses Pad B mesh",
            abs(results[0]["mesh_level"] - 23.0) < 1e-9,
            repr(results[0]),
        )

        empty = dialog.choose_sheet("Empty")
        check("empty sheet returns no mesh", empty is None)
        check("empty sheet clears previous mesh", dialog._mesh is None)
        check(
            "empty sheet says so",
            "no usable E / N / Lv points" in dialog.status.text(),
            dialog.status.text(),
        )
        try:
            dialog.calculate_query()
            check("empty sheet blocks single calc", False)
        except ValueError as exc:
            check(
                "empty sheet blocks single calc",
                "usable E / N / Lv" in str(exc),
                str(exc),
            )
        try:
            dialog.compute_bulk()
            check("empty sheet blocks bulk calc", False)
        except ValueError:
            check("empty sheet blocks bulk calc", True)

        notes = dialog.choose_sheet("Notes")
        check("notes sheet returns no mesh", notes is None)
        check("notes sheet keeps mesh cleared", dialog._mesh is None)
        return True
    finally:
        dialog.close()
        dialog.deleteLater()
        app.processEvents()


if __name__ == "__main__":
    sys.exit(main())
