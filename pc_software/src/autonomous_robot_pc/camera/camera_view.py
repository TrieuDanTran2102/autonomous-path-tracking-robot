"""Reusable aspect-preserving camera image widget."""

from __future__ import annotations

import cv2
from PySide6 import QtCore, QtGui, QtWidgets


class CameraView(QtWidgets.QLabel):
    clicked = QtCore.Signal(float, float)

    def __init__(self) -> None:
        super().__init__("CAMERA OFFLINE\nOpen PI CAMERA or start demo")
        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(460, 340)
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        self.setStyleSheet(
            "QLabel { background: #07090b; border: 1px solid #2b3440; "
            "border-radius: 4px; color: #8b97a6; font-size: 16px; }"
        )
        self._source: QtGui.QPixmap | None = None
        self._display_size: tuple[int, int] | None = None

    def set_frame(self, frame) -> None:
        height, width = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = QtGui.QImage(
            rgb.data, width, height, rgb.strides[0],
            QtGui.QImage.Format.Format_RGB888,
        )
        self._source = QtGui.QPixmap.fromImage(image.copy())
        self._render()

    def clear_frame(self) -> None:
        self._source = None
        self._display_size = None
        self.setPixmap(QtGui.QPixmap())
        self.setText("CAMERA OFFLINE\nOpen PI CAMERA or start demo")

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._render()

    def _render(self) -> None:
        if self._source is None:
            return
        scaled = self._source.scaled(
            self.size(),
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )
        self._display_size = (scaled.width(), scaled.height())
        self.setPixmap(scaled)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:  # noqa: N802
        if self._source is None or self._display_size is None:
            return
        display_width, display_height = self._display_size
        left = (self.width() - display_width) / 2
        top = (self.height() - display_height) / 2
        x = event.position().x() - left
        y = event.position().y() - top
        if 0 <= x < display_width and 0 <= y < display_height:
            self.clicked.emit(
                x * self._source.width() / display_width,
                y * self._source.height() / display_height,
            )
