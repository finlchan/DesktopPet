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
        check("survey starts with SOP", survey.startswith("SOP\n"), survey)
        check("survey has LHS", "\n\nLHS\n" in survey, survey)
        check("survey has RHS", "\n\nRHS\n" in survey, survey)
        sop_text, rest = survey.split("\n\nLHS\n", 1)
        lhs_text, rhs_text = rest.split("\n\nRHS\n", 1)
        check("SOP keeps its own lines", "◆ Design O/S:" not in sop_text, sop_text)
        check("LHS design O/S line", "◆ Design O/S:" in lhs_text, lhs_text)
        check("RHS design O/S line", "◆ Design O/S:" in rhs_text, rhs_text)
        got = a3.query_survey(
            bundle, report["northing"], report["easting"], report["level"]
        )
        check(
            "LHS design E",
            f"◆ Design E: {got['lhs']['design_easting']:.3f}" in survey,
            survey,
        )
        check(
            "RHS design N",
            f"◆ Design N: {got['rhs']['design_northing']:.3f}" in survey,
            survey,
        )
        check(
            "LHS design level",
            f"◆ Design Lv: {got['lhs']['design_level']:.4f}" in survey,
            survey,
        )
        check(
            "RHS design level",
            f"◆ Design Lv: {got['rhs']['design_level']:.4f}" in survey,
            survey,
        )
        check(
            "LHS design near section 1",
            abs(got["lhs"]["design_easting"] - report["left_easting"]) < 0.01
            and abs(got["lhs"]["design_level"] - report["left_level"]) < 0.001,
            repr((got["lhs"]["design_easting"], report["left_easting"])),
        )
        check(
            "LHS design offset about -4 m",
            abs(got["lhs"]["design_offset"] + 4.0) < 0.02,
            repr(got["lhs"]["design_offset"]),
        )
        check(
            "RHS design offset about +4 m",
            abs(got["rhs"]["design_offset"] - 4.0) < 0.02,
            repr(got["rhs"]["design_offset"]),
        )
        check(
            "centreline survey is +4 m from LHS",
            abs(got["lhs"]["offset"] - 4.0) < 0.02,
            repr(got["lhs"]["offset"]),
        )
        check(
            "centreline survey is -4 m from RHS",
            abs(got["rhs"]["offset"] + 4.0) < 0.02,
            repr(got["rhs"]["offset"]),
        )
        check(
            "LHS level diff is survey minus design",
            abs(
                got["lhs"]["level_diff"]
                - (report["level"] - got["lhs"]["design_level"])
            )
            < 1e-9,
            repr(got["lhs"]["level_diff"]),
        )
        lhs_pts = [
            (row["chainage"], row["lhs_easting"], row["lhs_northing"], row["lhs_level"])
            for row in bundle["rows"]
        ]
        rhs_pts = [
            (row["chainage"], row["rhs_easting"], row["rhs_northing"], row["rhs_level"])
            for row in bundle["rows"]
        ]
        lhs_hit = a2.survey_vs_design(
            lhs_pts, report["northing"], report["easting"], report["level"]
        )
        rhs_hit = a2.survey_vs_design(
            rhs_pts, report["northing"], report["easting"], report["level"]
        )
        check(
            "LHS offset is Alignment(2) survey_vs_design",
            abs(got["lhs"]["offset"] - lhs_hit["offset"]) < 1e-9,
            repr((got["lhs"]["offset"], lhs_hit["offset"])),
        )
        check(
            "RHS level diff is Alignment(2) survey_vs_design",
            abs(got["rhs"]["level_diff"] - rhs_hit["level_diff"]) < 1e-9,
            repr((got["rhs"]["level_diff"], rhs_hit["level_diff"])),
        )
        # A survey on the LHS design point is on that edge.
        on_lhs = a3.query_survey(
            bundle, report["left_northing"], report["left_easting"], report["left_level"]
        )
        check("survey on LHS offset", abs(on_lhs["lhs"]["offset"]) < 1e-4, repr(on_lhs["lhs"]["offset"]))
        check(
            "survey on LHS level",
            abs(on_lhs["lhs"]["level_diff"]) < 1e-4,
            repr(on_lhs["lhs"]["level_diff"]),
        )
        check(
            "survey on LHS matches its design O/S",
            abs(on_lhs["offset"] - on_lhs["lhs"]["design_offset"]) < 1e-5,
            repr((on_lhs["offset"], on_lhs["lhs"]["design_offset"])),
        )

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
            for side, e_key, lv_key in (
                ("lhs", "left_easting", "left_level"),
                ("rhs", "right_easting", "right_level"),
            ):
                edge = survey_got[side]
                at_ch = a3.query_chainage(loaded, edge["chainage"])
                check(
                    f"{side} design E @ {ch:g}",
                    abs(edge["design_easting"] - at_ch[e_key]) < 1e-4,
                    repr((edge["design_easting"], at_ch[e_key])),
                )
                check(
                    f"{side} design Lv @ {ch:g}",
                    abs(edge["design_level"] - at_ch[lv_key]) < 1e-4,
                    repr((edge["design_level"], at_ch[lv_key])),
                )
                # Same offset as projecting the survey onto that edge line.
                edge_pts = [
                    (row["chainage"], row[f"{side}_easting"], row[f"{side}_northing"], row[f"{side}_level"])
                    for row in loaded["rows"]
                ]
                projected = a2.survey_vs_design(
                    edge_pts, want["northing"] + 1.5, want["easting"] - 0.4, want["level"] + 0.2
                )
                check(
                    f"{side} offset matches edge projection @ {ch:g}",
                    abs(edge["offset"] - projected["offset"]) < 1e-9,
                    repr((edge["offset"], projected["offset"])),
                )
                check(
                    f"{side} level matches edge projection @ {ch:g}",
                    abs(edge["level_diff"] - projected["level_diff"]) < 1e-9,
                    repr((edge["level_diff"], projected["level_diff"])),
                )

    if failures:
        print(f"{len(failures)} failed", file=sys.stderr)
        return 1
    print("all passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
