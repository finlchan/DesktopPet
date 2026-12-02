"""Circular MAP toolbar icons — steel-blue / gold, no captions.

Same idea as the pet menu's round icon buttons: a gold ring, a line icon,
and a fill that rises on hover. The action name is not drawn; the MAP window
puts it on the hint line while the pointer is over the button.
"""

from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

# MAP chrome tokens (dialog.py MAP_GOLD / steel buttons).
_GOLD = QColor(201, 168, 76)
_GOLD_BRIGHT = QColor(232, 212, 139)
_STEEL = QColor(40, 58, 78, 225)
_STEEL_ICON = QColor(232, 242, 248)
_INK = QColor(30, 40, 50)
_HOVER_FILL = QColor(244, 248, 252, 248)
_CHECKED = QColor(201, 168, 76, 235)

MAP_RAIL_ICON_SIZE = 40
_ANIM_MS = 450


def _pen(color: QColor, width: float = 1.7) -> QPen:
    pen = QPen(color)
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def draw_gear(p: QPainter, c: QPointF, r: float, color: QColor) -> None:
    """設定 — cog with teeth that sit outside the ring."""
    p.setPen(_pen(color, 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    ring = r * 0.36
    p.drawEllipse(QRectF(c.x() - ring, c.y() - ring, ring * 2.0, ring * 2.0))
    hub = r * 0.12
    p.drawEllipse(QRectF(c.x() - hub, c.y() - hub, hub * 2.0, hub * 2.0))
    tooth_w = r * 0.16
    tooth_h = r * 0.18
    p.save()
    p.translate(c)
    for _i in range(8):
        p.drawRoundedRect(
            QRectF(-tooth_w / 2.0, -(ring + tooth_h - 1.0), tooth_w, tooth_h),
            1.2,
            1.2,
        )
        p.rotate(45)
    p.restore()


def draw_add(p: QPainter, c: QPointF, r: float, color: QColor) -> None:
    """Add bubble — plus inside a small bubble."""
    p.setPen(_pen(color, 1.7))
    p.setBrush(Qt.BrushStyle.NoBrush)
    bubble = r * 0.58
    p.drawEllipse(QRectF(c.x() - bubble, c.y() - bubble, bubble * 2.0, bubble * 2.0))
    arm = r * 0.30
    p.drawLine(QPointF(c.x() - arm, c.y()), QPointF(c.x() + arm, c.y()))
    p.drawLine(QPointF(c.x(), c.y() - arm), QPointF(c.x(), c.y() + arm))


def draw_connect(p: QPainter, c: QPointF, r: float, color: QColor) -> None:
    """Connect — two bubbles joined by a line that stops at each rim."""
    p.setPen(_pen(color, 1.7))
    p.setBrush(Qt.BrushStyle.NoBrush)
    rad = r * 0.28
    left = QPointF(c.x() - r * 0.42, c.y())
    right = QPointF(c.x() + r * 0.42, c.y())
    p.drawLine(QPointF(left.x() + rad, c.y()), QPointF(right.x() - rad, c.y()))
    for pt in (left, right):
        p.drawEllipse(QRectF(pt.x() - rad, pt.y() - rad, rad * 2.0, rad * 2.0))


def draw_disconnect(p: QPainter, c: QPointF, r: float, color: QColor) -> None:
    """Disconnect — two separate bubbles with an X in the gap."""
    p.setPen(_pen(color, 1.8))
    p.setBrush(Qt.BrushStyle.NoBrush)
    rad = r * 0.24
    left = QPointF(c.x() - r * 0.50, c.y())
    right = QPointF(c.x() + r * 0.50, c.y())
    arm = r * 0.18
    p.drawLine(QPointF(c.x() - arm, c.y() - arm), QPointF(c.x() + arm, c.y() + arm))
    p.drawLine(QPointF(c.x() - arm, c.y() + arm), QPointF(c.x() + arm, c.y() - arm))
    for pt in (left, right):
        p.drawEllipse(QRectF(pt.x() - rad, pt.y() - rad, rad * 2.0, rad * 2.0))


def draw_edit(p: QPainter, c: QPointF, r: float, color: QColor) -> None:
    """Edit — pencil."""
    p.save()
    p.translate(c)
    p.rotate(-42)
    p.setPen(_pen(color, 1.7))
    p.setBrush(Qt.BrushStyle.NoBrush)
    body = QRectF(-r * 0.20, -r * 0.58, r * 0.40, r * 0.86)
    p.drawRect(body)
    p.drawLine(QPointF(-r * 0.20, r * 0.28), QPointF(0.0, r * 0.64))
    p.drawLine(QPointF(r * 0.20, r * 0.28), QPointF(0.0, r * 0.64))
    p.drawLine(QPointF(-r * 0.20, -r * 0.36), QPointF(r * 0.20, -r * 0.36))
    p.restore()


def draw_delete(p: QPainter, c: QPointF, r: float, color: QColor) -> None:
    """Delete — trash bin."""
    p.setPen(_pen(color, 1.7))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(
        QPointF(c.x() - r * 0.46, c.y() - r * 0.28),
        QPointF(c.x() + r * 0.46, c.y() - r * 0.28),
    )
    p.drawLine(
        QPointF(c.x() - r * 0.16, c.y() - r * 0.28),
        QPointF(c.x() - r * 0.16, c.y() - r * 0.50),
    )
    p.drawLine(
        QPointF(c.x() - r * 0.16, c.y() - r * 0.50),
        QPointF(c.x() + r * 0.16, c.y() - r * 0.50),
    )
    p.drawLine(
        QPointF(c.x() + r * 0.16, c.y() - r * 0.50),
        QPointF(c.x() + r * 0.16, c.y() - r * 0.28),
    )
    bin_path = QPainterPath()
    bin_path.moveTo(c.x() - r * 0.38, c.y() - r * 0.18)
    bin_path.lineTo(c.x() + r * 0.38, c.y() - r * 0.18)
    bin_path.lineTo(c.x() + r * 0.28, c.y() + r * 0.55)
    bin_path.lineTo(c.x() - r * 0.28, c.y() + r * 0.55)
    bin_path.closeSubpath()
    p.drawPath(bin_path)
    p.drawLine(QPointF(c.x(), c.y() - r * 0.02), QPointF(c.x(), c.y() + r * 0.38))


def draw_fit(p: QPainter, c: QPointF, r: float, color: QColor) -> None:
    """Fit — four corner brackets around the view."""
    p.setPen(_pen(color, 1.8))
    p.setBrush(Qt.BrushStyle.NoBrush)
    outer = r * 0.58
    arm = r * 0.28
    for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        x = c.x() + sx * outer
        y = c.y() + sy * outer
        p.drawLine(QPointF(x, y), QPointF(x - sx * arm, y))
        p.drawLine(QPointF(x, y), QPointF(x, y - sy * arm))


RAIL_DRAWERS = {
    "settings": draw_gear,
    "add": draw_add,
    "connect": draw_connect,
    "disconnect": draw_disconnect,
    "edit": draw_edit,
    "delete": draw_delete,
    "fit": draw_fit,
}


class MapRailIconButton(QWidget):
    """One round toolbar icon. Checkable for 設定 and Connect.

    ``clicked(bool)`` matches QPushButton: the bool is the checked state
    (always false when the button is not checkable). ``toggled`` fires only
    when that state changes.
    """

    clicked = Signal(bool)
    toggled = Signal(bool)
    hover_entered = Signal(str)
    hover_left = Signal()

    def __init__(
        self,
        icon_key: str,
        action_name: str,
        parent=None,
        *,
        checkable: bool = False,
    ):
        super().__init__(parent)
        self.icon_key = icon_key
        self.action_name = action_name
        self._drawer = RAIL_DRAWERS[icon_key]
        self._checkable = bool(checkable)
        self._checked = False
        self._hover_t = 0.0
        self.setFixedSize(MAP_RAIL_ICON_SIZE, MAP_RAIL_ICON_SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(action_name)

        self._anim = QPropertyAnimation(self, b"hoverProgress", self)
        self._anim.setDuration(_ANIM_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

    def text(self) -> str:
        """No caption is drawn. The hint line carries ``action_name``."""
        return ""

    def isCheckable(self) -> bool:  # noqa: N802 — Qt naming
        return self._checkable

    def setCheckable(self, checkable: bool) -> None:  # noqa: N802
        self._checkable = bool(checkable)
        if not self._checkable and self._checked:
            self.setChecked(False)

    def isChecked(self) -> bool:  # noqa: N802
        return self._checked

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        checked = bool(checked) and self._checkable
        if self._checked == checked:
            return
        self._checked = checked
        self.update()
        self.toggled.emit(checked)

    def click(self) -> None:
        if not self.isEnabled():
            return
        if self._checkable:
            self.setChecked(not self._checked)
        self.clicked.emit(self.isChecked())

    def _get_hover_progress(self) -> float:
        return self._hover_t

    def _set_hover_progress(self, value: float) -> None:
        self._hover_t = max(0.0, min(1.0, float(value)))
        self.update()

    hoverProgress = Property(float, _get_hover_progress, _set_hover_progress)

    def _animate_to(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._hover_t)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._animate_to(1.0)
        self.hover_entered.emit(self.action_name)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._animate_to(0.0)
        self.hover_left.emit()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.click()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        t = self._hover_t
        checked = self._checked
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(1.25, 1.25, self.width() - 2.5, self.height() - 2.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_CHECKED if checked else _STEEL)
        painter.drawEllipse(rect)

        center = rect.center()
        icon_r = rect.width() * 0.40

        if checked:
            if t > 0.05:
                # A light wash so a checked icon still reads as hovered.
                clip = QPainterPath()
                clip.addEllipse(rect)
                painter.setClipPath(clip)
                wash = QColor(255, 248, 230, int(70 * t))
                painter.setBrush(wash)
                painter.drawEllipse(rect)
                painter.setClipping(False)
            self._drawer(painter, center, icon_r, _INK)
        else:
            clip = QPainterPath()
            clip.addEllipse(rect)
            painter.setClipPath(clip)
            if t > 0.001:
                h = rect.height()
                fill_top = rect.top() + h * (1.0 - t)
                painter.setBrush(_HOVER_FILL)
                painter.drawRect(
                    QRectF(rect.left() - 1.0, fill_top, rect.width() + 2.0, h * t + 3.0)
                )
            idle_y = center.y() - t * rect.height()
            hover_y = center.y() + (1.0 - t) * rect.height()
            self._drawer(painter, QPointF(center.x(), idle_y), icon_r, _STEEL_ICON)
            if t > 0.001:
                self._drawer(
                    painter, QPointF(center.x(), hover_y), icon_r, _INK
                )
            painter.setClipping(False)

        ring = _GOLD_BRIGHT if (checked or t > 0.25) else _GOLD
        pen = QPen(ring)
        pen.setWidthF(2.0 if (checked or t > 0.25) else 1.5)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(rect)
        painter.end()
