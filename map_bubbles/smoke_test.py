"""Headless smoke test for MAP bubbles (no GUI show required for save/normalize)."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

# Allow running from repo root: python -m map_bubbles.smoke_test
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_save_roundtrip() -> None:
    from map_bubbles.save import load_map, make_bubble, save_map

    cfg = {"map_bubbles": {"bubbles": [], "edges": []}}
    a = make_bubble(x=10, y=20, r=64, topic="A", path="/tmp/a")
    b = make_bubble(x=100, y=40, r=40, topic="B", url="https://example.com")
    save_map(cfg, [a, b], [{"a": a["id"], "b": b["id"]}])
    bubbles, edges = load_map(cfg)
    assert len(bubbles) == 2
    assert len(edges) == 1
    assert edges[0]["a"] < edges[0]["b"] or edges[0]["a"] != edges[0]["b"]
    by_id = {b["id"]: b for b in bubbles}
    assert by_id[a["id"]]["r"] == 64.0
    assert by_id[b["id"]]["r"] == 40.0


def test_blank_packaging_template() -> None:
    path = ROOT / "packaging" / "config.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "map_bubbles" in data
    assert data["map_bubbles"]["bubbles"] == []
    assert data["map_bubbles"]["edges"] == []
    # Blank template stays empty — no sample size / personal paths.
    assert list(data["map_bubbles"].keys()) == ["bubbles", "edges"]


def test_scene_qt() -> None:
    import math

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from map_bubbles.save import make_bubble
    from map_bubbles.scene import MapScene

    scene = MapScene()
    a = scene.add_bubble_from_dict(make_bubble(x=0, y=0, r=50, topic="Hub"))
    b = scene.add_bubble_from_dict(make_bubble(x=200, y=0, r=40, topic="Leaf"))
    edge = scene.add_edge_between(a, b)
    assert edge is not None
    assert len(scene.bubbles()) == 2
    assert len(scene.edges()) == 1
    # Edges stop at the outer rim, not centers
    line = edge.line()
    assert abs(line.x1() - 50.0) < 0.05, line
    assert abs(line.y1() - 0.0) < 0.05
    assert abs(line.x2() - 160.0) < 0.05, line  # 200 - 40
    assert abs(line.y2() - 0.0) < 0.05

    a.setPos(30, 10)
    edge.refresh()
    line = edge.line()
    c1x, c1y = 30.0, 10.0
    c2x, c2y = 200.0, 0.0
    dx, dy = c2x - c1x, c2y - c1y
    dist = math.hypot(dx, dy)
    ux, uy = dx / dist, dy / dist
    expect_x1 = c1x + ux * a.radius
    expect_y1 = c1y + uy * a.radius
    assert abs(line.x1() - expect_x1) < 0.05
    assert abs(line.y1() - expect_y1) < 0.05

    # Per-bubble size update refreshes rim endpoints
    a.set_radius(70)
    assert a.radius == 70.0
    edge.refresh()
    line = edge.line()
    dist = math.hypot(c2x - c1x, c2y - c1y)
    ux, uy = (c2x - c1x) / dist, (c2y - c1y) / dist
    assert abs(line.x1() - (c1x + ux * 70)) < 0.05

    scene.remove_bubble(a)
    assert len(scene.bubbles()) == 1
    assert len(scene.edges()) == 0
    del app


def test_edit_dialog_size_field() -> None:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from map_bubbles.dialog import BubbleEditDialog
    from map_bubbles.save import make_bubble
    from map_bubbles.scene import BubbleItem

    data = make_bubble(x=0, y=0, r=48, topic="Sized")
    item = BubbleItem(
        data["id"],
        topic=data["topic"],
        path=data["path"],
        url=data["url"],
        radius=data["r"],
    )
    dlg = BubbleEditDialog(item)
    assert abs(dlg.size_spin.value() - 48.0) < 0.01
    dlg.size_spin.setValue(80)
    topic, path, url, radius = dlg.values()
    assert topic == "Sized"
    assert radius == 80.0
    dlg.close()
    del app


def test_water_ripple() -> None:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from map_bubbles.save import make_bubble
    from map_bubbles.scene import MapScene, MapView
    from map_bubbles.water_ripple import (
        MAX_SIM_H,
        MAX_SIM_W,
        SEA_DISPLAY_DIVISOR,
        SEA_SURFACE_OPACITY,
        WaterRippleSim,
        apply_edge_fade,
        cover_fit_rect,
        load_sea_surface,
        paint_cover_sea,
        sea_paint_size,
    )
    from PySide6.QtGui import QImage
    import time

    sea = load_sea_surface()
    assert sea is not None and not sea.isNull(), "map_bubbles/assets/sea-surface.jpg must ship"
    # Original bundled photo stays high-res on disk (display buffer is lowered).
    assert sea.width() >= 1280 and sea.height() >= 720, (sea.width(), sea.height())
    assert abs(SEA_SURFACE_OPACITY - 0.80) < 1e-9
    assert SEA_DISPLAY_DIVISOR == 2
    paint_w, paint_h = sea_paint_size(1920, 1080, sea.width(), sea.height())
    assert paint_w <= sea.width() // 2 and paint_h <= sea.height() // 2, (paint_w, paint_h)
    assert paint_w < 1920 and paint_h < 1080
    # Default MAP window (760×560) is taller than half the photo, so it drops too.
    def_w, def_h = sea_paint_size(760, 560, sea.width(), sea.height())
    assert def_h <= sea.height() // 2 and def_w * def_h < 760 * 560, (def_w, def_h)

    # Cover-fit (not IgnoreAspectRatio stretch) for a wide viewport.
    scale, ox, oy, _ = cover_fit_rect(sea.width(), sea.height(), 800, 400)
    assert scale == max(800 / sea.width(), 400 / sea.height())
    assert ox >= 0 and oy >= 0

    sim = WaterRippleSim()
    bw, bh = sim.ensure_size(400, 300)
    assert bw >= 8 and bh >= 8
    # Quiet frame is the cover-fit sea at the viewport (lowered when the window exceeds half the photo).
    quiet = sim.render_upscaled(400, 300)
    assert not quiet.isNull()
    assert quiet.width() == 400 and quiet.height() == 300

    sim.disturb(bw / 2, bh / 2, radius=3, strength=200)
    assert sim.active
    sim.step()
    frame = sim.render_upscaled(400, 300)
    assert not frame.isNull()
    assert frame.width() == 400 and frame.height() == 300
    # Calm corner stays the unshifted sea; refraction only slides cells that have a gradient.
    assert quiet.pixel(6, 6) == frame.pixel(6, 6)

    # A large window must still simulate on the small buffer, not the viewport.
    big = WaterRippleSim()
    bw_big, bh_big = big.ensure_size(1920, 1080)
    assert bw_big <= MAX_SIM_W and bh_big <= MAX_SIM_H, (bw_big, bh_big)
    assert bw_big * bh_big <= MAX_SIM_W * MAX_SIM_H
    quiet_big = big.render_upscaled(1920, 1080)
    assert quiet_big.width() == 1920 and quiet_big.height() == 1080
    big.disturb(bw_big / 2, bh_big / 2, radius=4, strength=420)
    assert big.active
    big.step()
    t0 = time.perf_counter()
    active_big = big.render_upscaled(1920, 1080)
    refract_s = time.perf_counter() - t0
    # The old full-window / 640-class Python warp was ~200ms+. Block blits stay well under.
    assert refract_s < 0.15, refract_s
    assert active_big.width() == 1920 and active_big.height() == 1080
    assert quiet_big.pixel(16, 16) == active_big.pixel(16, 16)
    cx, cy = 960, 540
    changed = any(
        quiet_big.pixel(cx + dx, cy + dy) != active_big.pixel(cx + dx, cy + dy)
        for dy in range(-48, 49, 8)
        for dx in range(-48, 49, 8)
    )
    assert changed, "center splash should refract a visible ripple in the sea"

    # Edge fade helper is safe on a blank buffer.
    blank = QImage(64, 48, QImage.Format.Format_RGB32)
    paint_cover_sea(blank, sea)
    apply_edge_fade(blank)
    assert not blank.isNull()

    scene = MapScene()
    view = MapView(scene)
    view.resize(400, 300)
    view.show()
    bubble = scene.add_bubble_from_dict(make_bubble(x=0, y=0, topic="Ripple"))
    # Labels stay visible on the live item (not stamped into the refracted sea).
    assert bubble._label.opacity() > 0.5
    view._splash_at_view(80, 90, 4.0, 300.0)
    view._on_ripple_tick()
    assert view._cached_frame is not None and not view._cached_frame.isNull()
    view.hide()
    del app


def test_disconnect_clears_links() -> None:
    """Disconnect removes edges of the selected bubble; bubble stays."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from map_bubbles.save import make_bubble
    from map_bubbles.scene import MapScene

    scene = MapScene()
    a = scene.add_bubble_from_dict(make_bubble(x=0, y=0, topic="A"))
    b = scene.add_bubble_from_dict(make_bubble(x=120, y=0, topic="B"))
    c = scene.add_bubble_from_dict(make_bubble(x=60, y=80, topic="C"))
    scene.add_edge_between(a, b)
    scene.add_edge_between(a, c)
    assert len(scene.edges()) == 2
    n = scene.disconnect_bubble(a)
    assert n == 2
    assert len(scene.edges()) == 0
    assert len(scene.bubbles()) == 3
    assert a in scene.bubbles() or a.bubble_id in {x.bubble_id for x in scene.bubbles()}
    del app


def test_rename_refreshes_label() -> None:
    """Topic rename must update on-bubble text even when radius is unchanged."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from map_bubbles.save import make_bubble
    from map_bubbles.scene import BubbleItem

    data = make_bubble(x=0, y=0, r=52, topic="BUBBLE2")
    item = BubbleItem(
        data["id"],
        topic=data["topic"],
        path=data["path"],
        url=data["url"],
        radius=data["r"],
    )
    assert item._label.text() == "BUBBLE2"
    # Same radius as before — the old set_radius early-return skipped the label.
    item.set_fields("Renamed topic", "", "https://example.com", radius=52.0)
    assert item.topic == "Renamed topic"
    assert item._label.text() == "Renamed topic"
    assert item.to_dict()["topic"] == "Renamed topic"
    del app


def test_fill_opacity_and_pan_chrome() -> None:
    """Bubble fill ~60%; text full opacity; no scrollbars; MAP gold shell."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from map_bubbles.dialog import MapDialog, MapGoldShell
    from map_bubbles.save import make_bubble
    from map_bubbles.scene import (
        BUBBLE_FILL,
        BUBBLE_FILL_ALPHA,
        BUBBLE_TEXT,
        MapScene,
        MapView,
    )

    assert BUBBLE_FILL_ALPHA == int(round(255 * 0.60))
    assert BUBBLE_FILL.alpha() == BUBBLE_FILL_ALPHA
    assert BUBBLE_TEXT.alpha() == 255

    scene = MapScene()
    view = MapView(scene)
    assert (
        view.horizontalScrollBarPolicy()
        == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    )
    assert (
        view.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    )
    bubble = scene.add_bubble_from_dict(make_bubble(x=0, y=0, topic="Alpha"))
    assert bubble._label.opacity() == 1.0
    assert bubble._fill_color().alpha() == BUBBLE_FILL_ALPHA

    cfg = {"map_bubbles": {"bubbles": [], "edges": []}}
    dlg = MapDialog(cfg)
    assert isinstance(dlg._gold, MapGoldShell)
    assert dlg.view.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    # Title + toolbar live as overlays on the sea body (same gold frame).
    assert dlg._top.parent() is dlg._body
    assert dlg.view.parent() is dlg._body
    assert dlg._gold._grip_tl is not None
    assert dlg._gold._grip_br is not None
    assert dlg._gold._move_grip is not None
    from map_bubbles.dialog import MAP_MOVE_ICON_NAME, _load_window_move_pixmap
    from map_bubbles.water_ripple import _assets_root

    icon_path = _assets_root() / MAP_MOVE_ICON_NAME
    assert icon_path.is_file(), f"missing MAP move icon: {icon_path}"
    pix = _load_window_move_pixmap(20)
    assert not pix.isNull()
    assert not dlg._gold._move_grip.icon().isNull()
    dlg.resize(700, 500)
    dlg.show()
    app.processEvents()
    # Top-right placement inside the gold frame.
    mg = dlg._gold._move_grip
    assert mg.x() > dlg._gold.width() // 2
    assert mg.y() < 40
    # Toolbar is to the RIGHT of the MAP title (same horizontal row).
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtWidgets import QLabel

    from map_bubbles.icon_rail import MapRailIconButton

    title = dlg._top.findChild(QLabel, "mapTitle")
    assert title is not None

    def _same_row(widget, label) -> bool:
        return widget.y() < label.y() + label.height() and label.y() < widget.y() + widget.height()

    assert _same_row(dlg.btn_add, title)
    assert dlg.btn_add.x() > title.x() + title.width() - 2
    assert isinstance(dlg.btn_settings, MapRailIconButton)
    assert dlg.btn_settings.action_name == "設定"
    assert dlg.btn_settings.text() == ""
    names = [b.action_name for b in dlg._rail_buttons]
    assert names == [
        "設定",
        "Add bubble",
        "Connect",
        "Disconnect",
        "Edit",
        "Delete",
        "Fit",
    ]
    for b in dlg._rail_buttons:
        assert b.text() == ""
        assert b.findChildren(QLabel) == []
        assert _same_row(b, title)
        assert b.width() == b.height()
    assert dlg.view.ripple_enabled is True
    assert _same_row(dlg.btn_settings, title)
    dlg.btn_settings.click()
    app.processEvents()
    assert dlg.btn_settings.isChecked()
    assert dlg._settings_panel.isVisible()
    assert dlg._settings_panel.ripple_check.isChecked()
    # Ripples and background controls stay in the panel.
    dlg._settings_panel.ripple_check.setChecked(False)
    app.processEvents()
    assert dlg.view.ripple_enabled is False
    dlg._settings_panel.ripple_check.setChecked(True)
    app.processEvents()
    assert dlg.view.ripple_enabled is True
    dlg.btn_settings.click()
    app.processEvents()
    assert not dlg._settings_panel.isVisible()

    # Hovering an icon names it on the hint line; leaving restores the previous hint.
    base = dlg.status.text()
    assert "Pan empty space" in base

    def _enter(button) -> None:
        pos = QPointF(button.width() / 2, button.height() / 2)
        button.enterEvent(QEnterEvent(pos, pos, pos))

    def _leave(button) -> None:
        button.leaveEvent(QEvent(QEvent.Type.Leave))

    _enter(dlg.btn_add)
    assert dlg.status.text() == "Add bubble"
    _enter(dlg.btn_fit)
    assert dlg.status.text() == "Fit"
    # Leaving the previous icon must not wipe the icon now under the pointer.
    _leave(dlg.btn_add)
    assert dlg.status.text() == "Fit"
    # A status change while hovering is what leave restores.
    dlg._set_status("Connect mode: click first bubble, then second.")
    assert dlg.status.text() == "Fit"
    _leave(dlg.btn_fit)
    assert dlg.status.text() == "Connect mode: click first bubble, then second."
    dlg._set_status(base)
    assert dlg.status.text() == base

    dlg.btn_connect.click()
    app.processEvents()
    assert dlg.btn_connect.isChecked()
    assert "Connect mode" in dlg.status.text()
    dlg.btn_connect.setChecked(False)
    assert not dlg.btn_connect.isChecked()
    assert "Pan empty space" in dlg.status.text()
    dlg.hide()
    # Open path/URL toolbar button removed — double-click / Enter open instead.
    assert not hasattr(dlg, "btn_activate")
    assert dlg.btn_edit is not None
    assert dlg.btn_delete is not None
    assert dlg.btn_disconnect is not None
    dlg.close()
    del app


def test_appearance_blank_and_roundtrip() -> None:
    from map_bubbles.save import load_appearance, make_bubble, save_appearance, save_map

    cfg = {"map_bubbles": {"bubbles": [], "edges": []}}
    ripples, background = load_appearance(cfg)
    assert ripples is True and background == ""
    junk = {"map_bubbles": {"bubbles": [], "edges": [], "ripples": "yes", "background": 3}}
    ripples, background = load_appearance(junk)
    assert ripples is True and background == ""

    save_appearance(cfg, False, "")
    assert cfg["map_bubbles"]["ripples"] is False
    assert cfg["map_bubbles"]["background"] == ""
    bubble = make_bubble(topic="T")
    save_map(cfg, [bubble], [])
    assert cfg["map_bubbles"]["ripples"] is False
    assert cfg["map_bubbles"]["background"] == ""
    assert len(cfg["map_bubbles"]["bubbles"]) == 1
    assert load_appearance(cfg) == (False, "")
    # A blank template must not grow a personal path when bubbles are saved.
    blank = {"map_bubbles": {"bubbles": [], "edges": []}}
    save_map(blank, [], [])
    assert "background" not in blank["map_bubbles"]
    assert "ripples" not in blank["map_bubbles"]


def test_ripples_off_keeps_backdrop() -> None:
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from map_bubbles.scene import MapScene, MapView

    scene = MapScene()
    view = MapView(scene)
    view.resize(320, 200)
    view.show()
    app.processEvents()
    view.set_ripple_enabled(False)
    app.processEvents()
    assert view.ripple_enabled is False
    assert not view._tick.isActive()
    frame = view._cached_frame
    assert frame is not None and not frame.isNull()
    assert frame.width() == view.viewport().width()
    assert frame.height() == view.viewport().height()

    red = QImage(64, 48, QImage.Format.Format_RGB32)
    red.fill(QColor(220, 20, 20))
    blue = QImage(64, 48, QImage.Format.Format_RGB32)
    blue.fill(QColor(20, 40, 220))
    view.set_sea_image(red)
    app.processEvents()
    red_px = view._cached_frame.pixelColor(frame.width() // 2, frame.height() // 2)
    view.set_sea_image(blue)
    app.processEvents()
    blue_px = view._cached_frame.pixelColor(frame.width() // 2, frame.height() // 2)
    assert red_px != blue_px
    assert not view._tick.isActive()
    view.hide()
    del app


def test_dialogs_single_gold_border() -> None:
    """Settings, a calculator, and Bridge use one gold line — no stacked rings."""
    import tempfile
    from pathlib import Path

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    import desktop_pet as dp

    tmp = Path(tempfile.mkdtemp()) / "config.json"
    cfg = dp.ConfigManager(tmp)
    settings = dp.SettingsDialog(cfg)
    level = dp.LevelCalcDialog()
    bridge = dp.BridgeCalcDialog()
    for dlg in (settings, level, bridge):
        assert isinstance(dlg._calc_ornate_outer, dp.SingleGoldFrame)
        assert dlg._calc_ornate_mid is None
        assert dlg.findChildren(dp.OrnateBorderFrame) == []
        assert dlg._calc_ornate_inner._draw_inset_border is False
    assert settings.tabs.count() == 7
    assert settings.btn_save.text() == "Save"
    assert settings.image_path_edit is not None
    assert settings.window_mode.count() == 3
    settings.close()
    level.close()
    bridge.close()
    del app


def test_double_click_requests_activate() -> None:
    """Left double-click on a bubble emits request_activate (open path/URL)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from map_bubbles.save import make_bubble
    from map_bubbles.scene import MapScene

    scene = MapScene()
    bubble = scene.add_bubble_from_dict(
        make_bubble(x=0, y=0, topic="ClickMe", url="https://example.com")
    )
    activated: list = []
    edited: list = []
    scene.request_activate.connect(lambda b: activated.append(b))
    scene.request_edit.connect(lambda b: edited.append(b))

    class _FakeDbl:
        def scenePos(self):
            return QPointF(0, 0)

        def button(self):
            return Qt.MouseButton.LeftButton

        def accept(self):
            return None

    scene.mouseDoubleClickEvent(_FakeDbl())
    assert activated == [bubble], activated
    assert edited == []
    del app


def test_bubble_hover_pulses_ring_and_shows_path() -> None:
    """Pointer inside a bubble fades its ring and puts its path on the hint."""
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QEnterEvent, QImage, QMouseEvent, QPainter
    from PySide6.QtWidgets import QApplication, QStyleOptionGraphicsItem

    app = QApplication.instance() or QApplication([])
    from map_bubbles.save import make_bubble
    from map_bubbles.scene import (
        RING_PULSE_FLOOR,
        RING_PULSE_PERIOD_MS,
        BubbleItem,
        MapScene,
        MapView,
    )

    scene = MapScene()
    path_a = "/survey/jobs/station-12/field-book.txt"
    bubble = scene.add_bubble_from_dict(
        make_bubble(x=0, y=0, r=52, topic="Station 12", path=path_a)
    )
    other = scene.add_bubble_from_dict(
        make_bubble(x=180, y=0, r=52, topic="Bench", path="/survey/jobs/bench/notes.txt")
    )
    assert bubble.ring_opacity_scale() == 1.0
    assert other.ring_opacity_scale() == 1.0

    scene.set_pointer_bubble(bubble)
    assert scene._hovered_bubble is bubble
    assert scene._pulse_timer.isActive()
    # Enter starts at the normal ring — the fade eases away, it does not snap dim.
    assert bubble.ring_opacity_scale() == 1.0
    assert other.ring_opacity_scale() == 1.0

    samples = [bubble.ring_opacity_scale()]
    steps = 24
    dt = RING_PULSE_PERIOD_MS / 2 / steps
    for _ in range(steps):
        bubble.advance_ring_pulse(dt)
        samples.append(bubble.ring_opacity_scale())
    for i in range(len(samples) - 1):
        assert samples[i + 1] <= samples[i] + 1e-9, samples
    assert max(samples[i] - samples[i + 1] for i in range(len(samples) - 1)) < 0.08
    assert samples[-1] <= RING_PULSE_FLOOR + 0.02
    for _ in range(steps):
        bubble.advance_ring_pulse(dt)
    assert bubble.ring_opacity_scale() > 0.97

    def _rim_alpha(item: BubbleItem) -> int:
        side = 160
        img = QImage(side, side, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.translate(side / 2.0, side / 2.0)
        item.paint(painter, QStyleOptionGraphicsItem(), None)
        painter.end()
        # Just inside the outer stroke, on the ring band.
        px = img.pixelColor(int(side / 2 + item.radius - 3), int(side / 2))
        return px.alpha()

    bubble.advance_ring_pulse(0)  # keep phase; sample at the bright end
    # Force the dim end for a paint check, then restore by leaving.
    bubble._ring_phase = 3.141592653589793
    dim = _rim_alpha(bubble)
    scene.set_pointer_bubble(None)
    assert bubble.ring_opacity_scale() == 1.0
    assert not scene._pulse_timer.isActive()
    bright = _rim_alpha(bubble)
    assert dim < bright - 40, (dim, bright)
    assert bubble._label.opacity() == 1.0

    # Deleting the bubble under the pointer clears the hover.
    scene.set_pointer_bubble(bubble)
    scene.remove_bubble(bubble)
    assert scene._hovered_bubble is None
    assert other.ring_opacity_scale() == 1.0

    from map_bubbles.dialog import MapDialog

    cfg = {
        "map_bubbles": {
            "bubbles": [
                make_bubble(
                    x=0,
                    y=40,
                    r=64,
                    topic="Station 12",
                    path=path_a,
                    bubble_id="hover-a",
                ),
                make_bubble(
                    x=220,
                    y=40,
                    r=64,
                    topic="Bench",
                    path="/survey/jobs/bench/notes.txt",
                    bubble_id="hover-b",
                ),
            ],
            "edges": [],
        }
    }
    dlg = MapDialog(cfg)
    dlg.resize(880, 600)
    dlg.show()
    app.processEvents()
    base = dlg.status.text()
    assert "Pan empty space" in base
    target = next(b for b in dlg.scene.bubbles() if b.bubble_id == "hover-a")
    dlg.view.centerOn(target)
    app.processEvents()
    vp = dlg.view.viewport()
    center = dlg.view.mapFromScene(target.scenePos())

    def _move(widget, point: QPoint) -> None:
        local = QPointF(point)
        event = QMouseEvent(
            QEvent.Type.MouseMove,
            local,
            local,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(widget, event)

    _move(vp, QPoint(int(center.x()), int(center.y())))
    app.processEvents()
    assert dlg.scene._hovered_bubble is target, dlg.scene._hovered_bubble
    assert dlg.status.text() == path_a
    assert target.ring_opacity_scale() == 1.0

    # A status change while the pointer is inside is what leave restores.
    dlg._set_status("Connect mode: click first bubble, then second.")
    assert dlg.status.text() == path_a

    # Toolbar icon names still win while the pointer is on an icon.
    pos = QPointF(dlg.btn_edit.width() / 2, dlg.btn_edit.height() / 2)
    dlg.btn_edit.enterEvent(QEnterEvent(pos, pos, pos))
    assert dlg.status.text() == "Edit"
    dlg.btn_edit.leaveEvent(QEvent(QEvent.Type.Leave))
    assert dlg.status.text() == path_a

    outside = QPoint(4, dlg.view.viewport().height() - 4)
    _move(vp, outside)
    app.processEvents()
    assert dlg.scene._hovered_bubble is None
    assert dlg.status.text() == "Connect mode: click first bubble, then second."
    assert target.ring_opacity_scale() == 1.0

    # Leaving the canvas (toolbar / outside the window) also restores the hint.
    _move(vp, QPoint(int(center.x()), int(center.y())))
    assert dlg.status.text() == path_a
    QApplication.sendEvent(vp, QEvent(QEvent.Type.Leave))
    assert dlg.scene._hovered_bubble is None
    assert dlg.status.text() == "Connect mode: click first bubble, then second."
    assert target.ring_opacity_scale() == 1.0

    # Click, connect, and settings still do what they did.
    dlg._set_status(base)
    before = len(dlg.scene.bubbles())
    dlg.btn_connect.click()
    app.processEvents()
    assert dlg.btn_connect.isChecked()
    assert "Connect mode" in dlg.status.text()
    dlg.btn_connect.setChecked(False)
    assert not dlg.btn_connect.isChecked()
    dlg.btn_settings.click()
    app.processEvents()
    assert dlg._settings_panel.isVisible()
    dlg.btn_settings.click()
    app.processEvents()
    assert not dlg._settings_panel.isVisible()
    assert len(dlg.scene.bubbles()) == before
    dlg.hide()
    dlg.close()
    del app


def main() -> int:
    test_blank_packaging_template()
    test_save_roundtrip()
    test_scene_qt()
    test_edit_dialog_size_field()
    test_water_ripple()
    test_disconnect_clears_links()
    test_rename_refreshes_label()
    test_fill_opacity_and_pan_chrome()
    test_double_click_requests_activate()
    test_appearance_blank_and_roundtrip()
    test_ripples_off_keeps_backdrop()
    test_dialogs_single_gold_border()
    test_bubble_hover_pulses_ring_and_shows_path()
    print("map_bubbles smoke_test: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
