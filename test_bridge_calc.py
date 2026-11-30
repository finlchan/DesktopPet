#!/usr/bin/env python3
"""Bridge section calculator — example 3 m / 2 m / crossfall 5.

Run: python test_bridge_calc.py
"""

from __future__ import annotations

import math
import sys

from desktop_pet import bridge_chainage_offset, bridge_section


def main() -> int:
    failures = []

    def check(name, cond, detail=""):
        if cond:
            print(f"OK  {name}")
        else:
            failures.append(name)
            print(f"FAIL {name} {detail}", file=sys.stderr)

    os_m, centre, lowest, total = bridge_section(3, 2, 5)
    check("example O/S", os_m == 0.261, repr(os_m))
    check("example centre level", centre == 2.989, repr(centre))
    check("example lowest", lowest == 0.087, repr(lowest))
    check("example total", total == 3.076, repr(total))
    check(
        "example total is the two levels added",
        total == round(centre + lowest, 3),
        repr((centre, lowest, total)),
    )
    # Rounded identity from the section: O/S² + centre² ≈ thickness².
    check(
        "example pythagoras",
        abs(os_m ** 2 + centre ** 2 - 3 ** 2) < 0.005,
        repr(os_m ** 2 + centre ** 2),
    )
    # Example soffit half-width is 1 m, so lowest = O/S / thickness.
    check(
        "example lowest = O/S / thickness",
        lowest == round(os_m / 3, 3),
        repr((lowest, os_m / 3)),
    )

    # Closed form still holds when the half-width is not 1 m.
    theta = math.radians(10)
    os2, centre2, low2, total2 = bridge_section(4, 3, 10)
    check("10° O/S", os2 == round(4 * math.sin(theta), 3), repr(os2))
    check("10° centre", centre2 == round(4 * math.cos(theta), 3), repr(centre2))
    check("10° lowest", low2 == round(1.5 * math.sin(theta), 3), repr(low2))
    check("10° total", total2 == round(centre2 + low2, 3), repr(total2))
    check("10° lowest is not O/S / t", low2 != round(os2 / 4, 3))

    flat_os, flat_centre, flat_low, flat_total = bridge_section(3, 2, 0)
    check("flat O/S", flat_os == 0.0, repr(flat_os))
    check("flat centre", flat_centre == 3.0, repr(flat_centre))
    check("flat lowest", flat_low == 0.0, repr(flat_low))
    check("flat total", flat_total == 3.0, repr(flat_total))

    # Sign of the fall does not change the reported magnitudes.
    check("negative crossfall", bridge_section(3, 2, -5) == (0.261, 2.989, 0.087, 3.076))

    # Longitudinal fall: same t·sin θ, and it does not change the four crossfall results.
    chainage = bridge_chainage_offset(3, 5)
    check("chainage 3 m / 5°", chainage == 0.261, repr(chainage))
    check(
        "chainage matches O/S at the same angle",
        chainage == os_m,
        repr((chainage, os_m)),
    )
    check(
        "crossfall four unchanged beside a different longitudinal fall",
        bridge_section(3, 2, 5) == (0.261, 2.989, 0.087, 3.076)
        and bridge_chainage_offset(3, 0) == 0.0
        and bridge_chainage_offset(3, 10) == round(3 * math.sin(math.radians(10)), 3),
    )
    check("negative longitudinal fall", bridge_chainage_offset(3, -5) == 0.261)

    try:
        bridge_section(0, 2, 5)
        check("zero thickness rejected", False)
    except ValueError:
        check("zero thickness rejected", True)

    try:
        bridge_chainage_offset(3, 90)
        check("90° longitudinal fall rejected", False)
    except ValueError:
        check("90° longitudinal fall rejected", True)

    if failures:
        print(f"{len(failures)} failed", file=sys.stderr)
        return 1
    print("all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
