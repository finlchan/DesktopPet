"""Standalone 箱庭島 window for ocean / island acceptance (no full DesktopPet tray).

Run::

    python -m hakoniwa
    # or
    python -m hakoniwa.standalone

Opens ``HakoniwaIslandDialog`` with the AI+Three.js ocean-water skill path
wired in ``dialog`` / ``ocean_web``. Prints WebGPU status to the console and
shows an on-window banner. Optionally opens the skill HTML in the system
browser when ``--skill-browser`` is set (or when WebGPU fails inside Qt
WebEngine and ``--auto-skill-browser`` is set).
"""

from __future__ import annotations

import argparse
import sys
import webbrowser


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Standalone Hakoniwa island (acceptance).")
    p.add_argument(
        "--skill-browser",
        action="store_true",
        help="Always open the local ocean-water skill page in the default browser.",
    )
    p.add_argument(
        "--auto-skill-browser",
        action="store_true",
        default=True,
        help="If Qt WebEngine has no WebGPU, open the skill page in the browser (default).",
    )
    p.add_argument(
        "--no-auto-skill-browser",
        action="store_false",
        dest="auto_skill_browser",
        help="Do not open a browser when WebGPU is missing in WebEngine.",
    )
    p.add_argument(
        "--preset",
        default="Coastal breeze",
        help="ocean-water skill preset name (default: Coastal breeze).",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    # Import desktop_pet first so ornate-frame helpers exist for the dialog.
    import desktop_pet  # noqa: F401

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication, QLabel

    from hakoniwa.ocean_web import (
        apply_webgpu_chromium_flags,
        shared_skill_server,
        webengine_available,
    )

    apply_webgpu_chromium_flags()
    app = QApplication.instance() or QApplication(sys.argv)

    from hakoniwa import HakoniwaIslandDialog

    dlg = HakoniwaIslandDialog(None, None)
    dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    try:
        dlg.map.zoom_by(0.28)
    except Exception:
        pass

    banner = QLabel(dlg.hud)
    banner.setObjectName("hakoniwaAcceptanceBanner")
    banner.setStyleSheet(
        "QLabel#hakoniwaAcceptanceBanner {"
        " color:#e8f4f4; background:rgba(5,20,28,200);"
        " padding:8px 10px; border-radius:4px;"
        " font-family: Consolas, 'SF Mono', monospace; font-size: 12px;"
        "}"
    )
    banner.setWordWrap(True)
    banner.setGeometry(8, 36, min(520, max(dlg.width() - 24, 280)), 96)
    banner.show()

    server = shared_skill_server()
    skill_url = server.skill_url(aerial=True, preset=args.preset)
    print("Hakoniwa standalone acceptance", flush=True)
    print("  skill URL:", skill_url, flush=True)
    print("  WebEngine available:", webengine_available(), flush=True)

    opened_browser = False

    def open_skill_browser() -> None:
        nonlocal opened_browser
        if opened_browser:
            return
        opened_browser = True
        print("  opening skill page in system browser…", flush=True)
        webbrowser.open(skill_url)

    def refresh_banner() -> None:
        ocean = getattr(dlg.hud, "ocean", None)
        st = getattr(dlg.hud, "ocean_web_status", "") or "(pending)"
        live = bool(getattr(dlg.map, "live_ocean_background", False))
        ok = bool(ocean and getattr(ocean, "webgpu_ok", False))
        lines = [
            "箱庭島 standalone · AI+Three.js ocean-water skill",
            f"live_blit={live}  webgpu_ok={ok}",
            st,
            f"skill: {skill_url}",
        ]
        banner.setText("\n".join(lines))
        banner.adjustSize()
        banner.setFixedWidth(min(560, max(dlg.width() - 24, 280)))
        print(f"  status live={live} webgpu_ok={ok} :: {st}", flush=True)
        if args.skill_browser or (
            args.auto_skill_browser and ocean is not None and getattr(ocean, "_failed", False)
        ):
            open_skill_browser()
        if args.skill_browser and ocean is None:
            open_skill_browser()

    if args.skill_browser:
        QTimer.singleShot(400, open_skill_browser)
    QTimer.singleShot(1200, refresh_banner)
    QTimer.singleShot(3200, refresh_banner)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
