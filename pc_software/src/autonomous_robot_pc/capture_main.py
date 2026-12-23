"""Separate entry point for the ArUco image collection dashboard."""

from __future__ import annotations

import sys

from PySide6 import QtWidgets

from autonomous_robot_pc.capture_window import CaptureWindow


def main() -> int:
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    window = CaptureWindow()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
