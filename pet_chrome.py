"""Shared frameless-dialog chrome for Desktop Pet mini programs.

The 箱庭島 island window needs this chrome but must not depend on Desktop Pet
as a whole: it also ships as its own standalone EXE, whose files must never
carry Desktop Pet's personal config or save data. Desktop Pet imports these
names from here, so the styling has one source of truth.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QCursor, QLinearGradient, QPainter, QPainterPath, QPen, QBrush
from PySide6.QtWidgets import QDialog, QFrame, QLabel, QVBoxLayout


WINDOW_CENTER_ALPHA = 178  # round(255 * 0.70)
CALC_PANEL_ALPHA = 204  # round(255 * 0.80)

CALC_DIALOG_STYLE = f"""
    QDialog {{
        background-color: transparent;
        color: #e8e8e8;
        font-family: "Microsoft JhengHei", "Segoe UI", sans-serif;
        font-size: 9pt;
    }}
    QScrollArea {{
        background-color: transparent;
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background-color: transparent;
    }}
    QWidget#calcRoot {{
        background-color: transparent;
        color: #e8e8e8;
        border: none;
    }}
    QLabel {{ color: #d0d0d0; background-color: transparent; }}
    QLabel#calcSectionTitle {{
        color: #f5e6c8;
        font-weight: bold;
        font-size: 10pt;
        background-color: transparent;
    }}
    QLabel#calcResult {{
        background-color: rgba(26, 46, 26, 210);
        color: #7CFC7C;
        border: 1px solid #2d5a2d;
        border-radius: 4px;
        padding: 4px 8px;
        font-family: "Consolas", "Courier New", monospace;
        font-size: 9pt;
        margin-top: 2px;
    }}
    QLineEdit#calcNumeric {{
        background-color: rgba(42, 42, 42, 230);
        color: #f0f0f0;
        border: 1px solid #666;
        border-radius: 3px;
        padding: 2px 6px;
        min-height: 18px;
        max-height: 22px;
        selection-background-color: #3d5a80;
        selection-color: #ffffff;
    }}
    QLineEdit#calcNumeric:focus {{
        border: 1px solid #c9a84c;
    }}
    QPushButton {{
        background-color: rgba(51, 51, 51, 230);
        color: #f0f0f0;
        border: 1px solid #555;
        border-radius: 3px;
        padding: 3px 8px;
    }}
    QPushButton:hover {{ background-color: rgba(68, 68, 68, 240); }}
    QPushButton#calcAction {{
        background-color: rgba(44, 44, 44, 230);
        min-height: 22px;
        max-height: 24px;
        max-width: 120px;
        padding: 2px 10px;
        font-size: 9pt;
    }}
    QLabel#calcFieldCaption {{
        color: #d0d0d0;
        font-size: 9pt;
        padding: 0;
        margin: 0;
        background-color: transparent;
    }}
    QRadioButton {{
        color: #e0e0e0;
        spacing: 6px;
        background-color: transparent;
    }}
    QFrame#calcSection {{
        background-color: rgba(37, 37, 37, {CALC_PANEL_ALPHA});
        border: 1px solid rgba(58, 58, 58, 200);
        border-radius: 4px;
    }}
    QFrame#calcOrnateOuter, QFrame#calcOrnateMid {{
        background-color: transparent;
        border: none;
    }}
    /* Fills for calcWindowCenter / calcOrnateInner are painted in
       TranslucentFillFrame.paintEvent — QSS rgba is unreliable with
       WA_TranslucentBackground (often ignores alpha → identical looks). */
    QFrame#calcWindowCenter, QFrame#calcOrnateInner {{
        background-color: transparent;
        border: none;
    }}
"""

# Single gold border (same 1px line as the MAP window).
# The pad is only a drag hit-band; it is painted the same steel-blue as the
# content so it does not read as a second or third frame.
SINGLE_FRAME_PAD = 8
GOLD_LINE = QColor(201, 168, 76)          # #c9a84c
STEEL_PANEL = QColor(24, 48, 68, CALC_PANEL_ALPHA)


def _point_in_border_band(pos, rect, thickness):
    """True if pos lies in the outer ring of `rect` with the given thickness."""
    if thickness <= 0:
        return False
    x, y = pos.x(), pos.y()
    w, h = rect.width(), rect.height()
    if w <= 0 or h <= 0:
        return False
    return (
        x < thickness
        or y < thickness
        or x >= w - thickness
        or y >= h - thickness
    )


class _FrameBorderDragFilter(QObject):
    """
    Drag the frameless window only when the press lands in the ornate frame
    border band (gilt/wood margin). Presses inside the content rect are ignored.
    """

    def __init__(self, window, grip, border_thickness, parent=None):
        super().__init__(parent)
        self._window = window
        self._grip = grip
        self._border_thickness = int(border_thickness)
        self._drag_offset = None

    def eventFilter(self, obj, event):
        if obj is not self._grip:
            return False
        etype = event.type()
        if etype == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            pos = event.position().toPoint()
            if not _point_in_border_band(pos, self._grip.rect(), self._border_thickness):
                # Click is on the content side of this frame layer — do not drag.
                return False
            self._drag_offset = (
                event.globalPosition().toPoint()
                - self._window.frameGeometry().topLeft()
            )
            self._grip.grabMouse()
            return True
        if etype == QEvent.Type.MouseMove:
            if self._drag_offset is not None:
                self._window.move(
                    event.globalPosition().toPoint() - self._drag_offset
                )
                return True
            return False
        if etype == QEvent.Type.MouseButtonRelease:
            if event.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
                self._drag_offset = None
                self._grip.releaseMouse()
                return True
            return False
        return False


def enable_frame_border_drag(window, widget, border_thickness):
    """Drag `window` only from the border band of `widget` (keeps filter ref)."""
    filt = _FrameBorderDragFilter(window, widget, border_thickness, window)
    widget.installEventFilter(filt)
    widget.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
    grips = getattr(window, "_drag_grips", None)
    if grips is None:
        grips = []
        window._drag_grips = grips
    grips.append(filt)
    return filt


class SingleGoldFrame(QFrame):
    """One thin gold line around a steel-blue fill. Same chrome as the MAP window.

    The outer pad is the drag band. It uses the same steel-blue as the content
    panel, so the window reads as a single border rather than stacked rings.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("calcOrnateOuter")
        self._fill = QColor(STEEL_PANEL)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        # Fill only the drag pad. The content panel paints the hole itself,
        # so the two layers do not stack into a darker inner rectangle.
        r = self.rect()
        t = SINGLE_FRAME_PAD
        if r.width() > 2 * t and r.height() > 2 * t:
            outer = QPainterPath()
            outer.addRect(float(r.x()), float(r.y()), float(r.width()), float(r.height()))
            hole = QPainterPath()
            hole.addRect(
                float(r.x() + t),
                float(r.y() + t),
                float(r.width() - 2 * t),
                float(r.height() - 2 * t),
            )
            painter.fillPath(outer.subtracted(hole), self._fill)
        else:
            painter.fillRect(r, self._fill)
        painter.setPen(QPen(GOLD_LINE, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(r.adjusted(0, 0, -1, -1))
        painter.end()


class OrnateBorderFrame(QFrame):
    """
    Legacy thick gilt/wood ring. Dialogs no longer install this.

    Kept so older experiments can still construct it. New chrome is
    SingleGoldFrame via install_ornate_calc_frame.
    """

    def __init__(self, object_name, band_thickness, kind, parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self._band_thickness = int(band_thickness)
        self._kind = kind  # "gilt" | "wood"
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)

    def paintEvent(self, event):
        t = self._band_thickness
        if t <= 0:
            return
        r = self.rect()
        if r.width() <= 2 * t or r.height() <= 2 * t:
            return
        outer = QPainterPath()
        outer.addRect(float(r.x()), float(r.y()), float(r.width()), float(r.height()))
        hole = QPainterPath()
        hole.addRect(
            float(r.x() + t),
            float(r.y() + t),
            float(r.width() - 2 * t),
            float(r.height() - 2 * t),
        )
        ring = outer.subtracted(hole)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        if self._kind == "gilt":
            grad = QLinearGradient(r.topLeft(), r.bottomRight())
            grad.setColorAt(0.0, QColor(42, 28, 14))
            grad.setColorAt(0.22, QColor(107, 78, 30))
            grad.setColorAt(0.45, QColor(212, 175, 55))
            grad.setColorAt(0.55, QColor(240, 215, 140))
            grad.setColorAt(0.68, QColor(212, 175, 55))
            grad.setColorAt(0.85, QColor(107, 78, 30))
            grad.setColorAt(1.0, QColor(42, 28, 14))
            painter.fillPath(ring, QBrush(grad))
            painter.setPen(QPen(QColor(26, 16, 8), 1))
            painter.drawRect(r.adjusted(0, 0, -1, -1))
            painter.setPen(QPen(QColor(232, 212, 139), 1))
            painter.drawRect(r.adjusted(t - 1, t - 1, -(t), -(t)))
        else:
            grad = QLinearGradient(r.topLeft(), r.bottomLeft())
            grad.setColorAt(0.0, QColor(90, 61, 36))
            grad.setColorAt(0.5, QColor(58, 36, 20))
            grad.setColorAt(1.0, QColor(90, 61, 36))
            painter.fillPath(ring, QBrush(grad))
            painter.setPen(QPen(QColor(26, 18, 8), 1))
            painter.drawRect(r.adjusted(0, 0, -1, -1))
        painter.end()


class TranslucentFillFrame(QFrame):
    """
    Panel that paints an ARGB fill via QPainter (not QSS).

    QSS `background-color: rgba(...)` under WA_TranslucentBackground is
    unreliable: on this X11 path the alpha is often dropped so 60% vs 80%
    look identical; Windows can paint it fully opaque. paintEvent writes a
    real alpha into the ARGB window buffer.
    """

    def __init__(self, object_name, fill_color, parent=None, draw_inset_border=False):
        super().__init__(parent)
        self.setObjectName(object_name)
        self._fill = QColor(fill_color)
        self._draw_inset_border = bool(draw_inset_border)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)

    def set_fill_alpha(self, alpha):
        c = QColor(self._fill)
        c.setAlpha(int(alpha))
        self._fill = c
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.fillRect(self.rect(), self._fill)
        if self._draw_inset_border:
            r = self.rect().adjusted(0, 0, -1, -1)
            painter.setPen(QPen(QColor("#e8d48b"), 1))
            painter.drawLine(r.topLeft(), r.topRight())
            painter.drawLine(r.topLeft(), r.bottomLeft())
            painter.setPen(QPen(QColor("#7a5e18"), 1))
            painter.drawLine(r.topRight(), r.bottomRight())
            painter.drawLine(r.bottomLeft(), r.bottomRight())
        painter.end()


def install_ornate_calc_frame(dialog):
    """Single gold border and steel-blue panel. Returns the content layout.

    One line only — no nested gilt/wood rings and no inset second frame.
    The pad around the content is the drag band, painted the same steel-blue
    as the panel so it does not read as another frame.
    """
    shell = QVBoxLayout(dialog)
    shell.setContentsMargins(0, 0, 0, 0)
    shell.setSpacing(0)

    outer = SingleGoldFrame(dialog)
    outer_l = QVBoxLayout(outer)
    outer_l.setContentsMargins(
        SINGLE_FRAME_PAD,
        SINGLE_FRAME_PAD,
        SINGLE_FRAME_PAD,
        SINGLE_FRAME_PAD,
    )
    outer_l.setSpacing(0)

    inner = TranslucentFillFrame(
        "calcOrnateInner", QColor(STEEL_PANEL), outer, draw_inset_border=False
    )
    # Content must keep a normal arrow cursor (not inherit SizeAll from frame).
    inner.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
    inner_l = QVBoxLayout(inner)
    inner_l.setContentsMargins(12, 12, 12, 12)
    inner_l.setSpacing(8)

    outer_l.addWidget(inner)
    shell.addWidget(outer)
    dialog._calc_ornate_outer = outer
    dialog._calc_ornate_mid = None
    dialog._calc_window_center = inner
    dialog._calc_ornate_inner = inner
    enable_frame_border_drag(dialog, outer, SINGLE_FRAME_PAD)
    return inner_l


def make_dialog_title(text):
    """Inner window title label (not a drag handle — content stays clickable)."""
    title = QLabel(text)
    title.setObjectName("calcSectionTitle")
    title.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
    return title


def make_draggable_title(dialog_or_text, text=None):
    """
    Build the dialog title label. Title is NOT a drag grip (only the ornate
    frame border moves the window). Accepts make_draggable_title(text) or
    the older make_draggable_title(dialog, text) call shape.
    """
    if text is None:
        return make_dialog_title(dialog_or_text)
    return make_dialog_title(text)


class FramelessCalcDialog(QDialog):
    """
    Shared mini-program shell: frameless (no OS title bar), one gold border,
    steel-blue panel that composites against the desktop.
    Window drag only on that border band.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
        )
        # Required for child rgba() panels to composite against the desktop
        # (otherwise they blend onto an opaque system/back buffer).
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setStyleSheet(CALC_DIALOG_STYLE)
        self._drag_grips = []



MINI_PROGRAM_STYLE = f"""
    /* Countdown chrome on the wrapper frame; digit QLabel has no QSS padding
       (padding+border inside a tight QLabel clips glyph descents on Windows). */
    QFrame#pomodoroDisplayFrame {{
        background-color: rgba(16, 26, 16, {CALC_PANEL_ALPHA});
        border: 1px solid #2d5a2d;
        border-radius: 4px;
        min-height: 110px;
    }}
    QLabel#pomodoroDisplay {{
        color: #7CFC7C;
        background-color: transparent;
        border: none;
        padding: 0px;
        margin: 0px;
    }}
    QLabel#pomodoroClockRow {{
        color: #d8d8d8;
        font-size: 10pt;
        padding: 2px 2px;
        min-height: 20px;
    }}
    QLabel#pomodoroClockValue {{
        color: #e8f5e8;
        background-color: transparent;
        border: none;
        padding: 0px;
        margin: 0px;
    }}
    QPushButton#pomodoroWideAction {{
        background-color: rgba(44, 44, 44, 230);
        color: #f0f0f0;
        border: 1px solid #555;
        border-radius: 3px;
        min-height: 24px;
        max-height: 30px;
        min-width: 180px;
        max-width: 260px;
        padding: 3px 12px;
        font-size: 9pt;
    }}
    QProgressBar#pomodoroProgress {{
        background-color: rgba(42, 42, 42, 210);
        color: #f0f0f0;
        border: 1px solid #555;
        border-radius: 3px;
        min-height: 14px;
        max-height: 16px;
        text-align: center;
    }}
    QProgressBar#pomodoroProgress::chunk {{
        background-color: #3f8f3f;
        border-radius: 2px;
    }}
    QSpinBox {{
        background-color: rgba(42, 42, 42, 230);
        color: #f0f0f0;
        border: 1px solid #666;
        border-radius: 3px;
        padding: 2px 4px;
        min-height: 18px;
        max-height: 22px;
        selection-background-color: #3d5a80;
        selection-color: #ffffff;
    }}
    QSpinBox:focus {{ border: 1px solid #c9a84c; }}
    QTimeEdit {{
        background-color: rgba(42, 42, 42, 230);
        color: #f0f0f0;
        border: 1px solid #666;
        border-radius: 3px;
        padding: 2px 4px;
        min-height: 22px;
        max-height: 28px;
    }}
    QTimeEdit:focus {{ border: 1px solid #c9a84c; }}
    QPlainTextEdit#translateSource {{
        background-color: rgba(42, 42, 42, 230);
        color: #f0f0f0;
        border: 1px solid #666;
        border-radius: 3px;
        padding: 3px 5px;
        selection-background-color: #3d5a80;
        selection-color: #ffffff;
    }}
    QPlainTextEdit#translateSource:focus {{ border: 1px solid #c9a84c; }}
    QComboBox#translateLang {{
        background-color: rgba(42, 42, 42, 230);
        color: #f0f0f0;
        border: 1px solid #666;
        border-radius: 3px;
        padding: 2px 6px;
        min-height: 18px;
        max-height: 22px;
    }}
    QComboBox#translateLang:focus {{ border: 1px solid #c9a84c; }}
    QComboBox#translateLang QAbstractItemView {{
        background-color: rgba(42, 42, 42, 245);
        color: #f0f0f0;
        selection-background-color: #3d5a80;
        selection-color: #ffffff;
    }}
"""


