"""Headless checks for the standalone 箱庭島 EXE.

Run: ``python -m hakoniwa.standalone_smoke``

Guards the two things that broke or nearly broke this product:
1. The idle sim SQL must be bundled, or a frozen EXE cannot take its first turn.
2. The island is a separate program: no Desktop Pet module, config, or release.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from hakoniwa.standalone import CONFIG_NAME, ISLAND_VERSION, IslandConfig

ROOT = Path(__file__).resolve().parents[1]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_build_paths_bundle_the_sim_sql() -> None:
    """Both standalone build paths must copy the SQL next to the module."""
    for rel in ("build_hakoniwa_exe.bat", ".github/workflows/build-hakoniwa-standalone.yml"):
        text = _read(rel)
        assert "hakoniwa\\sql;hakoniwa/sql" in text, f"{rel} does not bundle hakoniwa\\sql"
    # The folder ships whole, so the advisor／achievement content goes with it.
    # Both build paths also assert the file exists, so a tree that lost it fails
    # the build instead of shipping an EXE with two empty island pages.
    assert (ROOT / "hakoniwa" / "sql" / "advisor_content.sql").is_file()
    assert (ROOT / "hakoniwa" / "sql" / "island_relations.sql").is_file()
    for rel in (
        "build_hakoniwa_exe.bat",
        ".github/workflows/build-hakoniwa-standalone.yml",
    ):
        text = _read(rel)
        assert "advisor_content.sql" in text, f"{rel} does not guard advisor_content.sql"
    # Portraits and dock icons live under hakoniwa/assets, which both builds
    # already add as a whole folder. Missing files would ship empty frames.
    assets = ROOT / "hakoniwa" / "assets"
    for advisor_id in ("serena", "mira", "shione", "akari", "gan"):
        path = assets / "advisors" / f"{advisor_id}.png"
        assert path.is_file() and path.stat().st_size > 1000, path
    for kind in ("notify", "build", "info", "guestbook", "settings"):
        path = assets / "icons" / f"{kind}.png"
        assert path.is_file() and path.stat().st_size > 500, path
    for kind in ("inora", "gleaner", "wrecker", "loiterer"):
        path = assets / "monsters" / f"{kind}.png"
        assert path.is_file() and path.stat().st_size > 1000, path
    for rel in (
        "build_hakoniwa_exe.bat",
        ".github/workflows/build-hakoniwa-standalone.yml",
    ):
        text = _read(rel)
        assert "hakoniwa\\assets;hakoniwa/assets" in text, (
            f"{rel} does not bundle hakoniwa\\assets"
        )
        assert "assets\\advisors\\serena.png" in text or "assets/advisors/serena.png" in text, (
            f"{rel} does not guard advisor portraits"
        )
        assert "assets\\monsters\\inora.png" in text or "assets/monsters/inora.png" in text, (
            f"{rel} does not guard monster portraits"
        )
    print("standalone build paths bundle the sim SQL OK")


def test_desktop_pet_builds_also_ship_the_sql() -> None:
    """While the island lives in this tree, Desktop Pet's builds must ship its SQL.

    Desktop Pet's `build.bat` and `build-windows.yml` bundle `--collect-submodules
    hakoniwa`, so they pull the island modules in with them. If the SQL is not
    added too, the Desktop Pet EXE fails the island's first hourly turn. This
    guard only applies while the sim is present; on a tree without it there is
    nothing to bundle.
    """
    if not (ROOT / "hakoniwa" / "simdb.py").exists():
        print("island sim not in this tree; Desktop Pet SQL guard skipped OK")
        return
    for rel in ("build.bat", ".github/workflows/build-windows.yml"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "hakoniwa\\sql;hakoniwa/sql" in text, (
            f"{rel} bundles the island modules but not hakoniwa\\sql"
        )
    print("Desktop Pet build paths ship the island SQL OK")


def test_ci_runs_the_exe_selftest_before_publishing() -> None:
    """The built EXE must prove it can load its SQL before a release is made."""
    workflow = _read(".github/workflows/build-hakoniwa-standalone.yml")
    assert "--selftest" in workflow, "CI must run the built EXE with --selftest"
    # The self-test step must come before the publish step, or a broken EXE ships.
    assert workflow.index("--selftest") < workflow.index("Publish EXE"), (
        "self-test must run before publishing"
    )
    # A windowed EXE has no console and cmd may not wait for it, so CI must use
    # Start-Process -Wait and read the report the EXE writes beside itself.
    assert "Start-Process" in workflow and "-Wait" in workflow, (
        "self-test must wait for the GUI EXE to finish"
    )
    assert "RESULT=OK" in workflow, "self-test must require RESULT=OK"
    assert "dist\\HakoniwaIsland.selftest.txt" in workflow, (
        "self-test must read the report from dist, beside the EXE"
    )
    print("CI self-tests the built EXE OK")


def test_standalone_entry_does_not_import_desktop_pet() -> None:
    """The island EXE must not pull Desktop Pet in at all."""
    src = _read("hakoniwa/standalone.py")
    code = "\n".join(
        line for line in src.splitlines() if not line.strip().startswith("#")
    )
    assert "import desktop_pet" not in code
    assert "from desktop_pet" not in code
    # The dialog reaches chrome through pet_chrome now.
    dialog = _read("hakoniwa/dialog.py")
    assert "import pet_chrome as dp" in dialog
    print("standalone entry avoids Desktop Pet OK")


def test_standalone_build_excludes_desktop_pet_data() -> None:
    """No Desktop Pet config template or extra packages in the island build."""
    bat = _read("build_hakoniwa_exe.bat")
    commands = "\n".join(
        line
        for line in bat.splitlines()
        if "PyInstaller" in line and not line.strip().upper().startswith("REM")
    )
    assert commands, "no PyInstaller command found in build_hakoniwa_exe.bat"
    assert '--add-data "packaging\\config.json;."' not in commands, (
        "island build must not ship Desktop Pet's config template"
    )
    assert "openpyxl" not in commands and "xlrd" not in commands, (
        "island build should not pull Excel deps"
    )
    for pkg in ("status_marquee", "map_bubbles", "alignment2", "desktop_pet"):
        assert pkg not in commands, f"island build should not bundle {pkg}"
    print("standalone build ships no Desktop Pet data OK")


def test_island_tag_cannot_collide_with_desktop_pet() -> None:
    """Desktop Pet releases are v*, so the island tag must use another prefix."""
    pet = _read(".github/workflows/build-windows.yml")
    island = _read(".github/workflows/build-hakoniwa-standalone.yml")
    assert '"v*"' in pet, "Desktop Pet workflow should still trigger on v*"
    assert '"hakoniwa-v*"' in island
    # The island workflow refuses any tag that is not hakoniwa-v*.
    assert 'hakoniwa-v*)' in island
    assert "not a hakoniwa-v" in island
    print("island release tag is separate from Desktop Pet OK")


def test_island_config_is_its_own_file() -> None:
    """Config lives beside the EXE and holds only server settings."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / CONFIG_NAME
        cfg = IslandConfig(path)
        assert cfg.get("hakoniwa", "server_url") == ""
        cfg.set(["hakoniwa", "server_url"], "https://nas.example/", save=True)
        assert path.is_file()
        assert IslandConfig(path).get("hakoniwa", "server_url") == "https://nas.example/"

        # Desktop Pet keys written into the file are ignored, never carried.
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["shortcuts"] = [{"name": "personal"}]
        raw["document_area"] = {"folders": ["C:/Users/me/secret"]}
        path.write_text(json.dumps(raw), encoding="utf-8")
        reloaded = IslandConfig(path)
        assert set(reloaded.config) == {"hakoniwa"}
        assert reloaded.get("shortcuts") is None
        assert reloaded.get("document_area") is None
        assert ISLAND_VERSION
    print("island config is standalone OK")


def test_selftest_takes_a_real_turn() -> None:
    """The same check CI runs against the EXE must pass from source too."""
    from hakoniwa.standalone import run_selftest

    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "selftest.txt"
        code = run_selftest(report)
        assert code == 0, f"self-test failed with code {code}"
        text = report.read_text(encoding="utf-8")
        assert "RESULT=OK" in text
        assert "policies=100" in text
        # The tables only grow as content is added, so the check is a floor:
        # a missing or truncated SQL file still fails, new rows do not.
        for table, floor in (
            ("spawn_rules", 90),
            ("disasters", 10),
            ("monster_stomp_effects", 9),
            ("seasons", 4),
        ):
            assert f"{table}=" in text, f"{table} missing from the self-test report"
            count = int(text.split(f"{table}=", 1)[1].splitlines()[0])
            assert count >= floor, (table, count)
        # The 秘書助理／成就 content SQL must be bundled too, or those two
        # pages come up empty in a frozen EXE.
        for table in (
            "advisors",
            "advisor_advice",
            "achievements",
            "advisor_levels",
            "advisor_events",
        ):
            assert f"{table}=" in text, f"{table} missing from the self-test report"
            count = int(text.split(f"{table}=", 1)[1].splitlines()[0])
            assert count > 0, (table, count)
    print("self-test takes a real idle turn OK")


def main() -> None:
    test_build_paths_bundle_the_sim_sql()
    test_desktop_pet_builds_also_ship_the_sql()
    test_ci_runs_the_exe_selftest_before_publishing()
    test_standalone_entry_does_not_import_desktop_pet()
    test_standalone_build_excludes_desktop_pet_data()
    test_island_tag_cannot_collide_with_desktop_pet()
    test_island_config_is_its_own_file()
    test_selftest_takes_a_real_turn()
    print("hakoniwa standalone smoke_test: OK")


if __name__ == "__main__":
    main()
