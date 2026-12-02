"""MAP window — single gold frame, sea backdrop, bubble canvas."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QIcon,
    QImage,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icon_rail import MapRailIconButton
from .save import load_appearance, load_map, make_bubble, save_appearance, save_map
from .scene import BubbleItem, MapScene, MapView
from .water_ripple import _assets_root

# Thin gold line around the whole MAP UI (single border — no multi-layer frames).
MAP_GOLD = QColor(201, 168, 76)          # #c9a84c
MAP_GOLD_BRIGHT = QColor(232, 212, 139)  # #e8d48b
MAP_GOLD_DIM = QColor(122, 94, 24)       # #7a5e18
MAP_BORDER_PX = 1
MAP_CORNER_ARM = 18          # 『 』 bracket arm length
MAP_CORNER_HIT = 22          # resize hit size
MAP_CHROME_PAD = 8           # inset inside the gold line
MAP_MOVE_GRIP_SIZE = 26      # top-right window-move grip
MAP_MOVE_ICON_NAME = "window-move.png"

MAP_FALLBACK_STYLE = """
QDialog {
    background-color: rgba(28, 40, 55, 230);
    color: #e8f2f8;
}
QPushButton {
    background-color: rgba(61, 90, 128, 230);
    color: #f0f6fa;
    border: 1px solid rgba(135, 206, 250, 160);
    border-radius: 3px;
    padding: 4px 10px;
}
QPushButton:hover { background-color: rgba(90, 130, 170, 240); }
QPushButton:checked { background-color: rgba(201, 168, 76, 220); color: #1e2832; }
QLineEdit {
    background-color: rgba(42, 42, 42, 230);
    color: #f0f0f0;
    border: 1px solid #666;
    border-radius: 3px;
    padding: 3px 6px;
}
QLabel { color: #e8f2f8; }
"""

MAP_OVERLAY_STYLE = """
QWidget#mapChromeOverlay, QWidget#mapChromeBottom {
    background-color: transparent;
}
QLabel#mapTitle {
    color: #f5e6c8;
    font-weight: bold;
    font-size: 11pt;
    background-color: transparent;
}
QLabel#mapStatus {
    color: #d0e0f0;
    font-size: 8.5pt;
    background-color: rgba(20, 32, 48, 120);
    padding: 2px 6px;
    border-radius: 2px;
}
QPushButton {
    background-color: rgba(40, 58, 78, 200);
    color: #f0f6fa;
    border: 1px solid rgba(201, 168, 76, 160);
    border-radius: 3px;
    padding: 4px 10px;
}
QPushButton:hover { background-color: rgba(61, 90, 128, 230); }
QPushButton:checked {
    background-color: rgba(201, 168, 76, 220);
    color: #1e2832;
}
QFrame#mapSettingsPanel {
    background-color: rgba(24, 48, 68, 238);
    color: #e8f2f8;
    border: 1px solid #c9a84c;
    border-radius: 4px;
}
QFrame#mapSettingsPanel QLabel { color: #e8f2f8; background: transparent; }
QFrame#mapSettingsPanel QCheckBox {
    color: #f5e6c8;
    spacing: 6px;
    background: transparent;
}
"""


def _open_local_path(path: str) -> None:
    target = Path(path)
    if not target.exists():
        raise FileNotFoundError(path)
    if sys.platform.startswith("win"):
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        import subprocess

        subprocess.Popen(["open", str(target)])
    else:
        import subprocess

        subprocess.Popen(["xdg-open", str(target)])


def _open_url(url: str) -> None:
    text = (url or "").strip()
    if not text:
        raise ValueError("Empty URL")
    qurl = QUrl.fromUserInput(text)
    if not qurl.isValid():
        raise ValueError(f"Invalid URL: {text}")
    if not QDesktopServices.openUrl(qurl):
        raise RuntimeError(f"Could not open URL: {text}")


class BubbleEditDialog(QDialog):
    """Edit 主題 / 電腦路徑 / 網站 / 大小 — at least one of topic/path/URL required."""

    def __init__(self, bubble: BubbleItem, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit bubble / 編輯氣泡")
        self.setMinimumWidth(420)
        self.setStyleSheet(MAP_FALLBACK_STYLE)
        layout = QFormLayout(self)

        self.topic_edit = QLineEdit(bubble.topic)
        self.topic_edit.setPlaceholderText("主題 / topic")
        self.path_edit = QLineEdit(bubble.path)
        self.path_edit.setPlaceholderText("電腦路徑 / local file or folder")
        path_row = QHBoxLayout()
        path_row.addWidget(self.path_edit)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        path_row.addWidget(browse)
        path_wrap = QWidget()
        path_wrap.setLayout(path_row)

        self.url_edit = QLineEdit(bubble.url)
        self.url_edit.setPlaceholderText("網站 / https://…")

        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(36.0, 120.0)
        self.size_spin.setDecimals(0)
        self.size_spin.setSingleStep(4.0)
        self.size_spin.setSuffix(" px")
        self.size_spin.setValue(float(bubble.radius))
        self.size_spin.setToolTip("Bubble radius (config field r); 36–120")

        layout.addRow("主題 (topic):", self.topic_edit)
        layout.addRow("電腦路徑 (path):", path_wrap)
        layout.addRow("網站 (URL):", self.url_edit)
        layout.addRow("大小 (size / r):", self.size_spin)

        hint = QLabel(
            "Fill at least one of topic / path / URL. Size is radius in pixels "
            "(saved as r). Use Edit on the toolbar to change fields; "
            "double-click a bubble (or Enter) to open its path/URL."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #9ab; font-size: 8.5pt;")
        layout.addRow(hint)

        buttons = QHBoxLayout()
        ok = QPushButton("OK")
        cancel = QPushButton("Cancel")
        ok.clicked.connect(self._accept)
        cancel.clicked.connect(self.reject)
        buttons.addStretch()
        buttons.addWidget(ok)
        buttons.addWidget(cancel)
        layout.addRow(buttons)

    def _browse(self) -> None:
        start = self.path_edit.text().strip() or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Choose file", start)
        if not path:
            path = QFileDialog.getExistingDirectory(self, "Choose folder", start) or ""
        if path:
            self.path_edit.setText(path)

    def _accept(self) -> None:
        topic = self.topic_edit.text().strip()
        path = self.path_edit.text().strip()
        url = self.url_edit.text().strip()
        if not (topic or path or url):
            QMessageBox.warning(
                self,
                "MAP",
                "Please set at least one of: topic, path, or URL.",
            )
            return
        self.accept()

    def values(self) -> tuple[str, str, str, float]:
        return (
            self.topic_edit.text().strip(),
            self.path_edit.text().strip(),
            self.url_edit.text().strip(),
            float(self.size_spin.value()),
        )


def _load_window_move_pixmap(side: int = 20) -> QPixmap:
    """Bundled 4-way arrow glyph for the top-right MAP window-move grip."""
    path = _assets_root() / MAP_MOVE_ICON_NAME
    pix = QPixmap(str(path)) if path.is_file() else QPixmap()
    if pix.isNull():
        return QPixmap()
    return pix.scaled(
        side,
        side,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


class _CornerResizeGrip(QWidget):
    """Transparent 『 or 』 corner hit target that resizes the MAP window."""

    def __init__(self, window: QDialog, mode: str, parent=None):
        super().__init__(parent)
        self._window = window
        self._mode = mode  # "tl" | "br"
        self.setFixedSize(MAP_CORNER_HIT, MAP_CORNER_HIT)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor))
        self.setToolTip("Drag to resize MAP")
        self._origin = QPoint()
        self._geom = QRect()
        self._active = False

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._active = True
        self._origin = event.globalPosition().toPoint()
        self._geom = QRect(self._window.geometry())
        self.grabMouse()
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._active:
            return
        global_pos = event.globalPosition().toPoint()
        dx = global_pos.x() - self._origin.x()
        dy = global_pos.y() - self._origin.y()
        g = QRect(self._geom)
        min_w = max(320, self._window.minimumWidth())
        min_h = max(240, self._window.minimumHeight())
        if self._mode == "br":
            self._window.resize(max(min_w, g.width() + dx), max(min_h, g.height() + dy))
        else:
            new_w = max(min_w, g.width() - dx)
            new_h = max(min_h, g.height() - dy)
            used_dx = g.width() - new_w
            used_dy = g.height() - new_h
            self._window.setGeometry(g.x() + used_dx, g.y() + used_dy, new_w, new_h)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._active:
            self._active = False
            self.releaseMouse()
            event.accept()


class _WindowMoveGrip(QToolButton):
    """Top-right 4-way arrow grip — drag moves the whole MAP window."""

    def __init__(self, window: QDialog, parent=None):
        super().__init__(parent)
        self._window = window
        self._drag_offset: QPoint | None = None
        self.setObjectName("mapWindowMoveGrip")
        self.setFixedSize(MAP_MOVE_GRIP_SIZE, MAP_MOVE_GRIP_SIZE)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
        self.setToolTip("Drag to move MAP window")
        self.setAutoRaise(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        icon_side = max(16, MAP_MOVE_GRIP_SIZE - 6)
        pix = _load_window_move_pixmap(icon_side)
        if not pix.isNull():
            self.setIcon(QIcon(pix))
            self.setIconSize(QSize(icon_side, icon_side))
        else:
            self.setText("✥")
        self.setStyleSheet(
            "QToolButton#mapWindowMoveGrip {"
            "  background: rgba(20, 32, 48, 100);"
            "  border: 1px solid rgba(201, 168, 76, 140);"
            "  border-radius: 3px;"
            "  padding: 1px;"
            "}"
            "QToolButton#mapWindowMoveGrip:hover {"
            "  background: rgba(40, 58, 78, 180);"
            "  border: 1px solid rgba(232, 212, 139, 200);"
            "}"
            "QToolButton#mapWindowMoveGrip:pressed {"
            "  background: rgba(201, 168, 76, 160);"
            "}"
        )

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._drag_offset = (
            event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
        )
        self.grabMouse()
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is None:
            super().mouseMoveEvent(event)
            return
        self._window.move(event.globalPosition().toPoint() - self._drag_offset)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self.releaseMouse()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class MapGoldShell(QWidget):
    """One thin gold border + 『 / 』 corner brackets that resize the MAP window."""

    def __init__(self, window: QDialog, parent=None):
        super().__init__(parent)
        self._window = window
        self.setObjectName("mapGoldShell")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setMouseTracking(True)
        self._drag_offset: QPoint | None = None

        inner = QVBoxLayout(self)
        inner.setContentsMargins(
            MAP_CHROME_PAD, MAP_CHROME_PAD, MAP_CHROME_PAD, MAP_CHROME_PAD
        )
        inner.setSpacing(0)
        self.content = QWidget(self)
        self.content.setObjectName("mapGoldContent")
        self.content.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.content.setAutoFillBackground(False)
        inner.addWidget(self.content)

        # Raised above content so corner hits / move grip are never covered by the sea view.
        self._grip_tl = _CornerResizeGrip(window, "tl", self)
        self._grip_br = _CornerResizeGrip(window, "br", self)
        self._move_grip = _WindowMoveGrip(window, self)
        self._grip_tl.raise_()
        self._grip_br.raise_()
        self._move_grip.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._grip_tl.move(0, 0)
        self._grip_br.move(
            self.width() - MAP_CORNER_HIT, self.height() - MAP_CORNER_HIT
        )
        # Top-right inside the gold frame (clear of 『 TL / 』 BR resize brackets).
        inset = max(4, MAP_CHROME_PAD - 2)
        self._move_grip.move(
            self.width() - inset - MAP_MOVE_GRIP_SIZE,
            inset,
        )
        self._grip_tl.raise_()
        self._grip_br.raise_()
        self._move_grip.raise_()

    def _border_band_hit(self, pos: QPoint) -> bool:
        t = MAP_CHROME_PAD
        r = self.rect()
        x, y = pos.x(), pos.y()
        return (
            x < t
            or y < t
            or x >= r.width() - t
            or y >= r.height() - t
        )

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(0, 0, -1, -1)

        # Single thin gold line around the whole MAP UI.
        painter.setPen(QPen(MAP_GOLD, MAP_BORDER_PX, Qt.PenStyle.SolidLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(r)

        # 『 top-left and 』 bottom-right corner brackets (resize grips).
        arm = MAP_CORNER_ARM
        pen = QPen(MAP_GOLD_BRIGHT, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap)
        painter.setPen(pen)
        ox, oy = 3, 3
        painter.drawLine(ox, oy, ox + arm, oy)
        painter.drawLine(ox, oy, ox, oy + arm)
        painter.setPen(QPen(MAP_GOLD_DIM, 1.5))
        painter.drawLine(ox, oy, ox + 5, oy + 5)

        bx = r.right() - 3
        by = r.bottom() - 3
        painter.setPen(pen)
        painter.drawLine(bx - arm, by, bx, by)
        painter.drawLine(bx, by - arm, bx, by)
        painter.setPen(QPen(MAP_GOLD_DIM, 1.5))
        painter.drawLine(bx, by, bx - 5, by - 5)
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        pos = event.position().toPoint()
        if self._border_band_hit(pos):
            self._drag_offset = (
                event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
            )
            self.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
            self.grabMouse()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None:
            self._window.move(
                event.globalPosition().toPoint() - self._drag_offset
            )
            event.accept()
            return
        pos = event.position().toPoint()
        if self._border_band_hit(pos):
            self.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self.releaseMouse()
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class MapSettingsPanel(QFrame):
    """Small MAP panel: water ripples on/off, and the sea backdrop image."""

    def __init__(self, host: "MapDialog", parent=None):
        super().__init__(parent or host)
        self.host = host
        self.setObjectName("mapSettingsPanel")
        self.setFixedWidth(248)
        self.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        title = QLabel("設定")
        title.setObjectName("mapTitle")
        layout.addWidget(title)

        self.ripple_check = QCheckBox("水波紋")
        self.ripple_check.setToolTip("Water ripple effect. The sea picture stays either way.")
        self.ripple_check.toggled.connect(host._on_ripple_toggled)
        layout.addWidget(self.ripple_check)

        self.bg_label = QLabel("背景：預設海面")
        self.bg_label.setWordWrap(True)
        layout.addWidget(self.bg_label)

        pick = QPushButton("選擇背景圖片…")
        pick.clicked.connect(host._pick_background)
        layout.addWidget(pick)

        reset = QPushButton("預設背景")
        reset.setToolTip("Use the bundled sea picture")
        reset.clicked.connect(host._reset_background)
        layout.addWidget(reset)

        close = QPushButton("關閉")
        close.clicked.connect(lambda: host._set_settings_open(False))
        layout.addWidget(close)

    def sync(self, ripples_on: bool, background_path: str) -> None:
        self.ripple_check.blockSignals(True)
        self.ripple_check.setChecked(bool(ripples_on))
        self.ripple_check.blockSignals(False)
        path = (background_path or "").strip()
        if not path:
            self.bg_label.setText("背景：預設海面")
            self.bg_label.setToolTip("")
            return
        name = Path(path).name or path
        if Path(path).is_file():
            self.bg_label.setText(f"背景：{name}")
        else:
            self.bg_label.setText(f"背景：找不到 {name}")
        self.bg_label.setToolTip(path)


class MapDialog(QDialog):
    """MAP: interconnected bubbles for topic / local path / website.

    One composition: sea water + title/toolbar chrome inside a single gold border.
    Title and toolbar share one horizontal row (MAP … then circular icons).
    Hovering an icon puts that action's name on the hint line; leaving restores
    the previous hint. Hovering a bubble fades its ring up and down and puts
    that bubble's path on the same hint line (an icon name still wins while
    the pointer is on a toolbar icon). 『 / 』 corner brackets resize; top-right
    4-way grip (or gold border) moves the window; empty-canvas drag pans the view.
    """

    def __init__(self, config_manager, parent=None):
        super().__init__(parent)
        self.cfg = config_manager
        self.setWindowTitle("MAP")
        self.setMinimumSize(640, 480)
        self.resize(760, 560)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setStyleSheet(MAP_OVERLAY_STYLE + MAP_FALLBACK_STYLE)

        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        self._gold = MapGoldShell(self, self)
        shell.addWidget(self._gold)

        # Body: MapView fills the gold frame; title/toolbar overlay on the sea.
        body_layout = QVBoxLayout(self._gold.content)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        self._body = QWidget(self._gold.content)
        self._body.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._body.setAutoFillBackground(False)
        body_layout.addWidget(self._body)

        self.scene = MapScene(self)
        self.view = MapView(self.scene, self._body)
        self.view.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        # Overlay chrome: MAP title + toolbar on one horizontal row (then status).
        self._top = QWidget(self._body)
        self._top.setObjectName("mapChromeOverlay")
        self._top.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        top_col = QVBoxLayout(self._top)
        top_col.setContentsMargins(8, 6, 8, 4)
        top_col.setSpacing(4)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title = QLabel("MAP")
        title.setObjectName("mapTitle")
        title.setFont(QFont("Microsoft JhengHei", 11, QFont.Weight.Bold))
        bar.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)

        self.btn_settings = MapRailIconButton("settings", "設定", checkable=True)
        self.btn_settings.clicked.connect(self._on_settings_clicked)
        self.btn_add = MapRailIconButton("add", "Add bubble")
        self.btn_connect = MapRailIconButton("connect", "Connect", checkable=True)
        self.btn_disconnect = MapRailIconButton("disconnect", "Disconnect")
        self.btn_edit = MapRailIconButton("edit", "Edit")
        self.btn_delete = MapRailIconButton("delete", "Delete")
        self.btn_fit = MapRailIconButton("fit", "Fit")
        self._rail_buttons = (
            self.btn_settings,
            self.btn_add,
            self.btn_connect,
            self.btn_disconnect,
            self.btn_edit,
            self.btn_delete,
            self.btn_fit,
        )
        self._hover_button = None
        self._hover_bubble = None
        for b in self._rail_buttons:
            b.hover_entered.connect(self._on_rail_hover)
            b.hover_left.connect(self._on_rail_leave)
            bar.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        bar.addStretch()
        top_col.addLayout(bar)

        self._status_base = (
            "Pan empty space · Wheel zoom · 『』 resize · "
            "Top-right ↕↔ moves window · Drag bubbles · Double-click open · "
            "Connect / Disconnect"
        )
        self.status = QLabel(self._status_base)
        self.status.setObjectName("mapStatus")
        self.status.setWordWrap(True)
        top_col.addWidget(self.status)

        self._bottom = QWidget(self._body)
        self._bottom.setObjectName("mapChromeBottom")
        self._bottom.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        bottom_row = QHBoxLayout(self._bottom)
        bottom_row.setContentsMargins(8, 4, 8, 6)
        bottom_row.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        bottom_row.addWidget(close_btn)

        self._body.installEventFilter(self)

        self._background_path = ""
        self._settings_panel = MapSettingsPanel(self, self._body)

        self.btn_add.clicked.connect(self._add_bubble)
        self.btn_connect.toggled.connect(self._toggle_connect)
        self.btn_disconnect.clicked.connect(self._disconnect_selected)
        self.btn_edit.clicked.connect(self._edit_selected)
        self.btn_delete.clicked.connect(self._delete_selected)
        self.btn_fit.clicked.connect(self.view.fit_bubbles)

        self.scene.request_edit.connect(self._edit_bubble)
        self.scene.request_activate.connect(self._activate_bubble)
        self.scene.changed_graph.connect(self._persist)
        self.scene.bubble_moved.connect(self._schedule_persist)
        self.scene.bubble_hovered.connect(self._on_bubble_hover)
        self.scene.connect_picked.connect(
            lambda _b: self._set_status("Connect: click the second bubble…")
        )

        self._persist_timer = QTimer(self)
        self._persist_timer.setSingleShot(True)
        self._persist_timer.setInterval(400)
        self._persist_timer.timeout.connect(self._persist)

        self._load()
        self._apply_saved_appearance()
        QTimer.singleShot(0, self._layout_overlays)

    def eventFilter(self, obj, event):  # noqa: N802
        from PySide6.QtCore import QEvent

        if obj is self._body and event.type() == QEvent.Type.Resize:
            self._layout_overlays()
        return super().eventFilter(obj, event)

    def _layout_overlays(self) -> None:
        """MapView fills the gold content; title/toolbar/close float on the sea."""
        r = self._body.rect()
        self.view.setGeometry(r)
        self._top.adjustSize()
        top_h = max(self._top.sizeHint().height(), self._top.height())
        self._top.setGeometry(0, 0, r.width(), top_h)
        self._bottom.adjustSize()
        bot_h = max(self._bottom.sizeHint().height(), 36)
        self._bottom.setGeometry(0, r.height() - bot_h, r.width(), bot_h)
        self._top.raise_()
        self._bottom.raise_()
        if self._settings_panel.isVisible():
            self._settings_panel.adjustSize()
            ph = max(self._settings_panel.sizeHint().height(), self._settings_panel.height())
            pw = self._settings_panel.width()
            x = 8
            y = top_h + 6
            if y + ph > r.height() - 8:
                y = max(8, r.height() - ph - 8)
            self._settings_panel.setGeometry(x, y, pw, ph)
            self._settings_panel.raise_()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._layout_overlays()

    def _show_hint(self) -> None:
        """Icon name wins, then the hovered bubble's path, then the base hint."""
        if self._hover_button is not None:
            self.status.setText(self._hover_button.action_name)
            return
        bubble = self._hover_bubble
        if bubble is not None:
            self.status.setText((bubble.path or "").strip())
            return
        self.status.setText(self._status_base)

    def _set_status(self, text: str) -> None:
        """Remember the real hint. Icon names and bubble paths stay on top."""
        self._status_base = text
        self._show_hint()

    def _on_rail_hover(self, name: str) -> None:
        self._hover_button = self.sender()
        self.status.setText(name)

    def _on_rail_leave(self) -> None:
        if self._hover_button is not self.sender():
            return
        self._hover_button = None
        self._show_hint()

    def _on_bubble_hover(self, item: object) -> None:
        self._hover_bubble = item if isinstance(item, BubbleItem) else None
        self._show_hint()

    def _on_settings_clicked(self, checked: bool) -> None:
        self._set_settings_open(bool(checked))

    def _set_settings_open(self, open_: bool) -> None:
        self.btn_settings.setChecked(open_)
        self._settings_panel.setVisible(open_)
        self._layout_overlays()

    def _apply_saved_appearance(self) -> None:
        ripples, background = load_appearance(self.cfg)
        self._background_path = background
        self._apply_background_path(background, persist=False)
        self.view.set_ripple_enabled(ripples)
        self._settings_panel.sync(self.view.ripple_enabled, self._background_path)

    def _persist_appearance(self) -> None:
        save_appearance(self.cfg, self.view.ripple_enabled, self._background_path)
        self._settings_panel.sync(self.view.ripple_enabled, self._background_path)

    def _on_ripple_toggled(self, checked: bool) -> None:
        self.view.set_ripple_enabled(bool(checked))
        self._persist_appearance()

    def _apply_background_path(self, path: str, *, persist: bool) -> bool:
        """Point the sea at ``path``. Empty path restores the bundled picture."""
        text = (path or "").strip()
        if not text:
            self._background_path = ""
            self.view.set_sea_image(None)
            if persist:
                self._persist_appearance()
            return True
        image = QImage(text)
        if image.isNull():
            return False
        self._background_path = text
        self.view.set_sea_image(image)
        if persist:
            self._persist_appearance()
        return True

    def _pick_background(self) -> None:
        start = self._background_path or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self,
            "選擇背景圖片",
            start,
            "Images (*.png *.jpg *.jpeg *.bmp *.webp);;All files (*)",
        )
        if not path:
            return
        if not self._apply_background_path(path, persist=True):
            QMessageBox.warning(self, "MAP", "Could not open that image.\n無法開啟這張圖片。")

    def _reset_background(self) -> None:
        self._apply_background_path("", persist=True)

    def _load(self) -> None:
        bubbles, edges = load_map(self.cfg)
        self.scene.clear_graph()
        for data in bubbles:
            self.scene.add_bubble_from_dict(data)
        id_map = {b.bubble_id: b for b in self.scene.bubbles()}
        for e in edges:
            a = id_map.get(e["a"])
            b = id_map.get(e["b"])
            if a and b:
                self.scene.add_edge_between(a, b)
        if not bubbles:
            starter = make_bubble(x=0, y=0, topic="主題 / Topic")
            self.scene.add_bubble_from_dict(starter)
            self._persist()
        QTimer.singleShot(0, self.view.fit_bubbles)

    def _persist(self) -> None:
        bubbles = [b.to_dict() for b in self.scene.bubbles()]
        edges = [
            {"a": e.bubble_a.bubble_id, "b": e.bubble_b.bubble_id}
            for e in self.scene.edges()
        ]
        save_map(self.cfg, bubbles, edges)

    def _schedule_persist(self) -> None:
        self._persist_timer.start()

    def _selected_bubbles(self) -> list[BubbleItem]:
        return [i for i in self.scene.selectedItems() if isinstance(i, BubbleItem)]

    def _add_bubble(self) -> None:
        center = self.view.mapToScene(self.view.viewport().rect().center())
        n = len(self.scene.bubbles())
        data = make_bubble(
            x=center.x() + (n % 5) * 20,
            y=center.y() + (n % 5) * 20,
            topic=f"Bubble {n + 1}",
        )
        item = self.scene.add_bubble_from_dict(data)
        self.scene.clearSelection()
        item.setSelected(True)
        self._edit_bubble(item)
        self._persist()

    def _toggle_connect(self, checked: bool) -> None:
        self.scene.set_connect_mode(checked)
        if checked:
            self.view.setDragMode(self.view.DragMode.NoDrag)
            self._set_status("Connect mode: click first bubble, then second.")
        else:
            self.view.setDragMode(self.view.DragMode.ScrollHandDrag)
            self._set_status(
                "Pan empty space · Wheel zoom · 『』 resize · "
                "Top-right ↕↔ moves window · Drag bubbles · Double-click open · "
                "Connect / Disconnect"
            )

    def _disconnect_selected(self) -> None:
        """清除選取泡泡的所有連結 (keep bubbles; remove edges only)."""
        items = self._selected_bubbles()
        if not items:
            QMessageBox.information(
                self,
                "MAP",
                "Select a bubble first, then Disconnect to clear its links.\n"
                "請先選取泡泡，再按 Disconnect 消除連結。",
            )
            return
        removed = 0
        for item in items:
            removed += self.scene.disconnect_bubble(item)
        if removed:
            self._set_status(f"Disconnected {removed} link(s) / 已消除 {removed} 條連結")
            self._persist()
        else:
            self._set_status("Selected bubble has no links / 選取的泡泡沒有連結")

    def _edit_selected(self) -> None:
        items = self._selected_bubbles()
        if not items:
            QMessageBox.information(self, "MAP", "Select a bubble first.")
            return
        self._edit_bubble(items[0])

    def _edit_bubble(self, item: BubbleItem) -> None:
        dlg = BubbleEditDialog(item, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            topic, path, url, radius = dlg.values()
            item.set_fields(topic, path, url, radius=radius)
            self.view.mark_backdrop_dirty()
            self._persist()

    def _activate_selected(self) -> None:
        items = self._selected_bubbles()
        if not items:
            QMessageBox.information(self, "MAP", "Select a bubble first.")
            return
        self._activate_bubble(items[0])

    def _activate_bubble(self, item: BubbleItem) -> None:
        path = (item.path or "").strip()
        url = (item.url or "").strip()
        if not path and not url:
            QMessageBox.information(
                self,
                "MAP",
                "This bubble has no path or URL. Edit it to add one.",
            )
            return
        errors = []
        opened = []
        if url:
            try:
                _open_url(url)
                opened.append(f"URL {url}")
            except Exception as exc:
                errors.append(str(exc))
        if path:
            try:
                _open_local_path(path)
                opened.append(f"path {path}")
            except Exception as exc:
                errors.append(str(exc))
        if opened:
            self._set_status("Opened: " + "; ".join(opened))
        if errors:
            QMessageBox.warning(self, "MAP", "\n".join(errors))

    def _delete_selected(self) -> None:
        items = self._selected_bubbles()
        if not items:
            QMessageBox.information(self, "MAP", "Select a bubble to delete.")
            return
        for item in items:
            self.scene.remove_bubble(item)
        self._persist()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self._delete_selected()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._activate_selected()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and self.btn_connect.isChecked():
            self.btn_connect.setChecked(False)
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._persist()
        super().closeEvent(event)
