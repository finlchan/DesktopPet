#!/usr/bin/env python3
"""Alignment(3) reads an OSCH2_AOut workbook and matches Alignment(2) queries.

Run: python test_alignment3.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import alignment2 as a2
import alignment3 as a3

# Four stations from an Alignment(2) OSCH2_AOut, around the PR #113 chainage.
_STATIONS = [
    (1803.819, 833049.2027635915, 840782.821030028, 16.9292188,
     833052.4755169372, 840785.1208312234, 17.2064188,
     833045.9300102459, 840780.5212288327, 16.6520188),
    (1804.819, 833049.7764594473, 840782.0019620928, 16.9026188,
     833053.0562444567, 840784.2917241531, 17.1798188,
     833046.4966744381, 840779.7122000325, 16.6254188),
    (1805.819, 833050.3476428301, 840781.1811400896, 16.8760188,
     833053.6344287082, 840783.4608415156, 17.1532188,
     833047.060856952, 840778.9014386637, 16.5988188),
    (1806.819, 833050.9163083766, 840780.3585717254, 16.8494188,
     833054.210064263, 840782.6281911123, 17.1266188,
     833047.6225524903, 840778.0889523387, 16.5722188),
]


def _write_stations(path: Path) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "OSCH2_AOut"
    ws.append(list(a2.AOUT_HEADERS))
    for row in _STATIONS:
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

    with tempfile.TemporaryDirectory() as tmp:
        book = Path(tmp) / "OSCH2_AOut.xlsx"
        _write_stations(book)
        bundle = a3.parse_aout_workbook(book)
        check("station count", bundle["meta"]["count"] == 4, repr(bundle["meta"]))
        text = a3.format_chainage_result(bundle, 1804.901)
        print(text)
        check("centreline easting", "◆ Easting: 833049.823" in text, text)
        check("centreline northing", "◆ Northing: 840781.935" in text, text)
        check("centreline level", "◆ Level: 16.9004" in text, text)
        check("longitudinal fall", "◆ Longitudinal fall: -2.66%" in text, text)
        check("LHS level and fall", "◆ LHS Lv: 17.1776  (fall 6.93%)" in text, text)
        check("RHS level and fall", "◆ RHS Lv: 16.6232  (fall -6.93%)" in text, text)
        report = a3.query_chainage(bundle, 1804.901)
        left_dist = (
            (report["left_easting"] - report["easting"]) ** 2
            + (report["left_northing"] - report["northing"]) ** 2
        ) ** 0.5
        right_dist = (
            (report["right_easting"] - report["easting"]) ** 2
            + (report["right_northing"] - report["northing"]) ** 2
        ) ** 0.5
        check("LHS about 4 m", abs(left_dist - 4.0) < 0.01, repr(left_dist))
        check("RHS about 4 m", abs(right_dist - 4.0) < 0.01, repr(right_dist))
        check("LHS E above LHS Lv", text.index("◆ LHS E:") < text.index("◆ LHS Lv:"))
        check("LHS N above LHS Lv", text.index("◆ LHS N:") < text.index("◆ LHS Lv:"))
        check("RHS E above RHS Lv", text.index("◆ RHS E:") < text.index("◆ RHS Lv:"))
        check("fall under level", text.index("◆ Level:") < text.index("◆ Longitudinal fall:"))

        # Survey of the design centreline lands on the chainage with ~0 offset.
        survey = a3.format_survey_result(
            bundle, report["northing"], report["easting"], report["level"]
        )
        check("survey chainage", "◆ Chainage: 1804.901" in survey, survey)
        check("survey on line", "(on line)" in survey, survey)

        # Round-trip: Alignment(2) design → AOut file → Alignment(3).
        design = a2.parse_alignment2_workbook(
            Path("testdata/alignment2_sample.xlsx"), step=1.0
        )
        aout_path = Path(tmp) / "roundtrip.xlsx"
        a2.write_aout_workbook(aout_path, design["aout"])
        loaded = a3.parse_aout_workbook(aout_path)
        check(
            "round-trip count",
            loaded["meta"]["count"] == design["meta"]["count"],
            repr((loaded["meta"], design["meta"])),
        )
        for frac in (0.0, 0.25, 0.5, 0.73, 1.0):
            ch = design["meta"]["ch_start"] + (
                design["meta"]["ch_end"] - design["meta"]["ch_start"]
            ) * frac
            got = a3.query_chainage(loaded, ch)
            want = a2.design_at_chainage(design["points"], ch, design["crossfall"])
            edges = a2.edge_en_at_chainage(design["aout"], ch, design["crossfall"])
            grade = a2.vertical_grade_at(design["vertical"], ch)
            for key in ("easting", "northing", "level", "left_level", "right_level"):
                check(
                    f"{key} @ {ch:g}",
                    abs(got[key] - want[key]) < 1e-6,
                    repr((got[key], want[key])),
                )
            check(
                f"grade @ {ch:g}",
                abs(got["grade"] - grade) < 1e-9,
                repr((got["grade"], grade)),
            )
            check(
                f"LHS E @ {ch:g}",
                abs(got["left_easting"] - edges["left_easting"]) < 1e-6,
                repr((got["left_easting"], edges["left_easting"])),
            )
            check(
                f"RHS N @ {ch:g}",
                abs(got["right_northing"] - edges["right_northing"]) < 1e-6,
                repr((got["right_northing"], edges["right_northing"])),
            )
            survey_pt = a2.survey_vs_design(
                design["points"], want["northing"] + 1.5, want["easting"] - 0.4, want["level"] + 0.2
            )
            survey_got = a3.query_survey(
                loaded, want["northing"] + 1.5, want["easting"] - 0.4, want["level"] + 0.2
            )
            for key in ("chainage", "offset", "level_diff", "design_easting"):
                check(
                    f"survey {key} @ {ch:g}",
                    abs(survey_got[key] - survey_pt[key]) < 1e-6,
                    repr((survey_got[key], survey_pt[key])),
                )

    if failures:
        print(f"{len(failures)} failed", file=sys.stderr)
        return 1
    print("all passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
