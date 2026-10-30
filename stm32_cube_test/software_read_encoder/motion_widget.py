"""Scalable four-wheel motion view. All calls are made on the Qt UI thread."""

from __future__ import annotations

import math
import time

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from motion_model import RobotState, WHEELS


COLORS = {"FL": "#a78bfa", "FR": "#9de16f", "RL": "#22d3ee", "RR": "#ff9f1a"}


class RobotCanvas(QtWidgets.QWidget):
    def __init__(self, state: RobotState, parent=None) -> None:
        super().__init__(parent)
        self.state = state
        self.setMinimumSize(400, 300)
        self.phase = dict.fromkeys(WHEELS, 0.0)
        self.visual_speed = dict.fromkeys(WHEELS, 0.0)
        self._last_tick = time.monotonic()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._animate)
        self.timer.start()

    def _animate(self) -> None:
        now = time.monotonic()
        dt = min(0.1, now - self._last_tick)
        self._last_tick = now
        self.state.tick(now)
        measured = self.state.encoder_status(now) == "MEASURED"
        for wheel in WHEELS:
            effective = self.state.effective(wheel) if self.state.connected else 0.0
            if effective == 0:
                target = 0.0
            elif wheel in ("RL", "RR") and measured:
                speed = self.state.encoder_speeds[wheel]
                target = math.copysign(min(abs(speed) * 0.22, 500.0), speed)
            else:
                target = effective * 2.5  # visual estimate only, never shown as a speed
            blend = min(1.0, dt * 9.0)
            self.visual_speed[wheel] += (target - self.visual_speed[wheel]) * blend
            if effective == 0:
                self.visual_speed[wheel] = 0.0
            self.phase[wheel] = (self.phase[wheel] + self.visual_speed[wheel] * dt) % 360.0
        self.update()

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:  # noqa: N802
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("#0d1218"))
        scale = min(self.width() / 520.0, self.height() / 350.0)
        p.translate((self.width() - 520.0 * scale) / 2.0,
                    (self.height() - 350.0 * scale) / 2.0)
        p.scale(scale, scale)
        self._draw_chassis(p)
        positions = {"FL": (187, 92), "FR": (333, 92),
                     "RL": (187, 260), "RR": (333, 260)}
        for wheel, (x, y) in positions.items():
            self._draw_wheel(p, wheel, x, y)
            self._draw_callout(p, wheel, x, y)
        self._draw_motion(p)
        p.end()

    def _draw_chassis(self, p: QtGui.QPainter) -> None:
        p.setPen(QtGui.QPen(QtGui.QColor("#5b6b7a"), 2))
        p.setBrush(QtGui.QColor("#25313c"))
        p.drawRoundedRect(QtCore.QRectF(208, 65, 104, 222), 17, 17)
        p.setPen(QtGui.QPen(QtGui.QColor("#8295a5"), 2))
        p.setBrush(QtGui.QColor("#19232d"))
        p.drawRoundedRect(QtCore.QRectF(226, 105, 68, 146), 10, 10)
        p.setPen(QtGui.QColor("#d7dde5"))
        font = p.font()
        font.setBold(True)
        font.setPixelSize(13)
        p.setFont(font)
        p.drawText(QtCore.QRectF(220, 24, 80, 24), Qt.AlignmentFlag.AlignCenter, "FRONT ▲")
        p.setPen(QtGui.QColor("#8b97a6"))
        p.drawText(QtCore.QRectF(228, 156, 64, 30), Qt.AlignmentFlag.AlignCenter, "ROBOT")
        p.drawText(QtCore.QRectF(226, 294, 68, 24), Qt.AlignmentFlag.AlignCenter, "REAR")

    def _draw_wheel(self, p: QtGui.QPainter, wheel: str, x: int, y: int) -> None:
        color = QtGui.QColor(COLORS[wheel])
        p.save()
        p.translate(x, y)
        style = (Qt.PenStyle.DashLine if wheel in ("FL", "FR") or
                 self.state.encoder_status() != "MEASURED" else Qt.PenStyle.SolidLine)
        p.setPen(QtGui.QPen(QtGui.QColor("#718296"), 2, style))
        p.setBrush(QtGui.QColor("#111923"))
        p.drawRoundedRect(QtCore.QRectF(-29, -34, 58, 68), 13, 13)
        p.setPen(QtGui.QPen(color, 2))
        p.setBrush(QtGui.QColor("#343a32"))
        p.drawEllipse(QtCore.QPointF(0, 0), 25, 25)
        p.rotate(self.phase[wheel])
        for angle in range(0, 360, 60):
            p.save()
            p.rotate(angle)
            p.setPen(QtGui.QPen(color, 4, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap))
            p.drawLine(QtCore.QPointF(0, -6), QtCore.QPointF(0, -21))
            p.restore()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor("#d6d9c2"))
        p.drawEllipse(QtCore.QPointF(0, 0), 5, 5)
        p.restore()

    def _draw_callout(self, p: QtGui.QPainter, wheel: str, x: int, y: int) -> None:
        left = wheel in ("FL", "RL")
        color = QtGui.QColor(COLORS[wheel])
        start_x = 139 if left else 381
        end_x = x - 32 if left else x + 32
        p.setPen(QtGui.QPen(color, 1.5))
        p.drawLine(QtCore.QPointF(start_x, y), QtCore.QPointF(end_x, y))
        p.setBrush(color)
        tip = end_x
        side = -6 if left else 6
        p.drawPolygon(QtGui.QPolygonF([
            QtCore.QPointF(tip, y), QtCore.QPointF(tip + side, y - 4),
            QtCore.QPointF(tip + side, y + 4)]))
        effective = self.state.effective(wheel) if self.state.connected else 0.0
        direction = "FORWARD" if effective > 0 else "REVERSE" if effective < 0 else "STOP"
        sign = "+" if effective > 0 else "−" if effective < 0 else ""
        command = f"set {self.state.duties[wheel]}%, target {sign}{abs(effective):.0f}%"
        if wheel in ("FL", "FR"):
            sensor = "ESTIMATED · no encoder"
        else:
            sensor_state = self.state.encoder_status()
            if sensor_state == "MEASURED":
                sensor = (f"{self.state.encoder_rpm.get(wheel, 0.0):+,.1f} RPM · "
                          f"{self.state.encoder_speed_mps.get(wheel, 0.0):+,.3f} m/s")
            else:
                sensor = sensor_state
        x0 = 5 if left else 383
        align = Qt.AlignmentFlag.AlignRight if left else Qt.AlignmentFlag.AlignLeft
        font = p.font()
        font.setPixelSize(12)
        font.setBold(True)
        p.setFont(font)
        p.setPen(color)
        p.drawText(QtCore.QRectF(x0, y - 36, 132, 17), align, f"{wheel}  {direction}")
        font.setBold(False)
        font.setPixelSize(11)
        p.setFont(font)
        p.setPen(QtGui.QColor("#d7dde5"))
        p.drawText(QtCore.QRectF(x0, y - 18, 132, 15), align, command)
        p.setPen(QtGui.QColor("#8b97a6"))
        p.drawText(QtCore.QRectF(x0, y + 5, 132, 16), align, sensor)
        if effective:
            p.setPen(color)
            p.drawText(QtCore.QRectF(x0, y + 20, 132, 17), align,
                       "↻" if effective > 0 else "↺")

    def _draw_motion(self, p: QtGui.QPainter) -> None:
        if not self.state.connected:
            return
        mode = self.state.mode
        p.setPen(QtGui.QPen(QtGui.QColor("#e1e8f0"), 3))
        p.setBrush(QtGui.QColor("#e1e8f0"))
        if mode in ("forward", "reverse"):
            up = mode == "forward"
            a = 224 if up else 191
            end = 131 if up else 245
            p.drawLine(QtCore.QPointF(260, a), QtCore.QPointF(260, end))
            tip = end - 10 if up else end + 10
            p.drawPolygon(QtGui.QPolygonF([
                QtCore.QPointF(260, tip), QtCore.QPointF(253, end),
                QtCore.QPointF(267, end)]))
        elif mode in ("turn left", "turn right"):
            left = mode == "turn left"
            path = QtGui.QPainterPath(QtCore.QPointF(260, 227))
            path.quadTo(QtCore.QPointF(192 if left else 328, 161),
                        QtCore.QPointF(240 if left else 280, 118))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setBrush(QtGui.QColor("#e1e8f0"))
            tip = 233 if left else 287
            p.drawPolygon(QtGui.QPolygonF([
                QtCore.QPointF(tip, 110), QtCore.QPointF(240 if left else 280, 122),
                QtCore.QPointF(250 if left else 270, 116)]))
        elif mode in ("rotate left", "rotate right"):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QtCore.QRectF(232, 149, 56, 56), 20 * 16, 305 * 16)
            p.setBrush(QtGui.QColor("#e1e8f0"))
            left = mode == "rotate left"
            p.drawPolygon(QtGui.QPolygonF([
                QtCore.QPointF(285 if left else 278, 162),
                QtCore.QPointF(286 if left else 289, 174),
                QtCore.QPointF(275 if left else 278, 169)]))


class MotionPanel(QtWidgets.QFrame):
    def __init__(self, state: RobotState, parent=None) -> None:
        super().__init__(parent)
        self.state = state
        self.setObjectName("panel")
        self.setMinimumWidth(400)
        self.setMaximumWidth(460)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(9, 7, 9, 7)
        layout.setSpacing(4)
        heading = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("ROBOT MOTION")
        title.setObjectName("sectionTitle")
        self.status = QtWidgets.QLabel()
        self.status.setObjectName("mono")
        heading.addWidget(title)
        heading.addStretch()
        heading.addWidget(self.status)
        layout.addLayout(heading)
        self.canvas = RobotCanvas(state)
        layout.addWidget(self.canvas, 1)
        layout.addSpacing(10)
        self.summary = QtWidgets.QLabel()
        self.summary.setObjectName("mono")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        legend = QtWidgets.QLabel(
            "FL purple · FR green · RL cyan · RR orange    "
            "Measured: solid · ESTIMATED: no encoder")
        legend.setObjectName("muted")
        legend.setWordWrap(True)
        layout.addWidget(legend)
        note = QtWidgets.QLabel("Chart Pause freezes chart only · wheel targets ramp in firmware")
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        self.state.tick()
        self.status.setText(self.state.status)
        color = "#2ecc71" if self.state.status == "LIVE" else "#f5c518"
        if not self.state.connected:
            color = "#e5484d"
        self.status.setStyleSheet(f"color: {color};")
        parts = []
        for wheel in WHEELS:
            effective = self.state.effective(wheel) if self.state.connected else 0.0
            parts.append(f"{wheel} {effective:+.0f}%")
        self.summary.setText(
            f"Commanded wheel target · {self.state.mode.upper()} · limit {self.state.pwm_limit}%\n" +
            "   ".join(parts))
        self.canvas.update()
