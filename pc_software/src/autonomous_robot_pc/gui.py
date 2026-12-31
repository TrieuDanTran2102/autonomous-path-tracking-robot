"""Dark Qt dashboard for camera localization, route setup and motor overview."""

from __future__ import annotations

import logging
import math
import sys
import time
import uuid
from collections.abc import Mapping
from pathlib import Path

import cv2
import yaml
from PySide6 import QtCore, QtGui, QtWidgets

from autonomous_robot_pc.camera.aruco_localizer import MarkerOffset
from autonomous_robot_pc.camera.camera_view import CameraView
from autonomous_robot_pc.camera.calibration import (
    CalibrationCheckPoint,
    FloorCalibration,
    evaluate_calibration,
    save_calibration_report,
)
from autonomous_robot_pc.camera.frame import CapturedFrame
from autonomous_robot_pc.camera.demo_camera import DemoCamera
from autonomous_robot_pc.camera.local_camera import (
    CameraState,
    LocalCameraWorker,
    default_capture_factory,
)
from autonomous_robot_pc.camera.pose_filter import PoseFilterConfig
from autonomous_robot_pc.camera.pose_processor import PoseProcessor
from autonomous_robot_pc.camera.pose_stream import (
    PoseEstimator,
    PoseRateTracker,
    PoseSample,
    PoseStatus,
    PoseStream,
)
from autonomous_robot_pc.communication.connection_service import PI_API_PORT, ConnectionService
from autonomous_robot_pc.communication.http_client import (
    DEMO_PI_TOKEN,
    ROBOT_COMMANDS,
    DemoPiTransport,
    MotorTelemetryReply,
    PiError,
    PiHttpClient,
    PiReply,
)
from autonomous_robot_pc.communication.pose_uplink import PoseUplink
from autonomous_robot_pc.connection_panel import ConnectionPanel
from autonomous_robot_pc.models import MotorTelemetrySample, Waypoint, WheelCode
from autonomous_robot_pc.mission_history_panel import MissionHistoryPanel
from autonomous_robot_pc.mission_reports import SyncResult, sync_mission_reports
from autonomous_robot_pc.monitoring.mission_history import summary_line
from autonomous_robot_pc.monitoring.logger import PoseCsvLogger, summarize_pose_csv
from autonomous_robot_pc.path.csv_io import load_waypoints, save_waypoints
from autonomous_robot_pc.path.path_validation import validate_waypoints

_WRITE_AUTH_ERRORS = {
    "unauthorized": "Pi từ chối token (HTTP 401)",
    "forbidden": "Pi từ chối yêu cầu (HTTP 403)",
}
POSE_CREDENTIALS_DEBOUNCE_MS = 400   # chờ ô IP/token ngừng đổi rồi mới đổi client của bộ gửi pose
MOTOR_TELEMETRY_POLL_MS = 500
MOTOR_TELEMETRY_MAX_AGE_MS = 2000
MOTOR_STATUS_POLL_MS = 500
MISSION_REPORT_POLL_MS = 3000   # ask the Pi for newly finished mission runs
MISSION_HISTORY_SCAN_MS = 1500  # look for new report folders on disk; needs no Pi link
MOTOR_STATUS_MAX_AGE_MS = 2000

COLOR_BG = "#0b0d10"
COLOR_PANEL = "#12161c"
COLOR_BORDER = "#232a33"
COLOR_TEXT = "#d7dde5"
COLOR_MUTED = "#8b97a6"
WHEEL_COLORS = {"FL": "#a78bfa", "FR": "#9de16f", "RL": "#22d3ee", "RR": "#ff9f1a"}

STYLESHEET = f"""
QWidget {{
    background: {COLOR_BG}; color: {COLOR_TEXT};
    font-family: "Segoe UI", "Inter", Arial, sans-serif; font-size: 13px;
}}
QFrame#panel, QGroupBox {{
    background: {COLOR_PANEL}; border: 1px solid {COLOR_BORDER}; border-radius: 6px;
}}
QGroupBox {{ margin-top: 10px; padding: 10px 8px 8px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 5px; color: {COLOR_MUTED}; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: 18px; font-weight: 700; }}
QLabel#sectionTitle {{ color: {COLOR_MUTED}; font-size: 11px; font-weight: 700; }}
QLabel#muted {{ color: {COLOR_MUTED}; }}
QLabel#value {{ font-family: Consolas, monospace; font-size: 14px; }}
QPushButton {{
    background: #1a2029; border: 1px solid #2b3440; border-radius: 4px;
    padding: 7px 12px; color: {COLOR_TEXT};
}}
QPushButton:hover {{ background: #222b36; border-color: #3a4757; }}
QPushButton:pressed {{ background: #10151b; }}
QPushButton:disabled {{ background: #11151a; border-color: #1e252d; color: #566170; }}
QPushButton[role="primary"] {{ background: #1565c0; border-color: #1e7be0; color: white; font-weight: 700; }}
QPushButton[role="danger"]:enabled {{ background: #8e2424; border-color: #b33333; color: white; font-weight: 700; }}
QDoubleSpinBox, QListWidget {{
    background: #07090b; border: 1px solid #2b3440; border-radius: 4px;
    padding: 5px 7px; color: {COLOR_TEXT}; font-family: Consolas, monospace;
}}
QDoubleSpinBox:focus, QListWidget:focus {{ border-color: #1f6feb; }}
QListWidget::item:selected {{ background: #1f6feb; color: white; }}
QSplitter::handle {{ background: #151a21; }}
QTableWidget {{
    background: #07090b; border: 1px solid #2b3440; gridline-color: #1a2029;
    selection-background-color: #1f3a5f; selection-color: {COLOR_TEXT};
}}
QHeaderView::section {{
    background: #11161c; color: {COLOR_MUTED}; border: 0; border-right: 1px solid #1a2029;
    border-bottom: 1px solid #2b3440; padding: 4px 8px; font-size: 11px; font-weight: 700;
}}
"""

class MotorCanvas(QtWidgets.QWidget):
    """Static four-wheel overview; no speed is implied without telemetry."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(280)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802
        return QtCore.QSize(300, 280)

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:  # noqa: N802
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QtGui.QColor("#0d1218"))
        scale = min(self.width() / 300, self.height() / 280)
        painter.translate((self.width() - 300 * scale) / 2, (self.height() - 280 * scale) / 2)
        painter.scale(scale, scale)

        painter.setPen(QtGui.QPen(QtGui.QColor("#5b6b7a"), 2))
        painter.setBrush(QtGui.QColor("#25313c"))
        painter.drawRoundedRect(QtCore.QRectF(105, 42, 90, 198), 16, 16)
        painter.setBrush(QtGui.QColor("#19232d"))
        painter.drawRoundedRect(QtCore.QRectF(122, 80, 56, 120), 9, 9)
        painter.setPen(QtGui.QColor(COLOR_TEXT))
        painter.drawText(QtCore.QRectF(100, 13, 100, 24), QtCore.Qt.AlignmentFlag.AlignCenter, "FRONT ▲")
        painter.setPen(QtGui.QColor(COLOR_MUTED))
        painter.drawText(QtCore.QRectF(118, 128, 64, 25), QtCore.Qt.AlignmentFlag.AlignCenter, "ROBOT")
        painter.drawText(QtCore.QRectF(118, 246, 64, 22), QtCore.Qt.AlignmentFlag.AlignCenter, "REAR")

        for code, x, y in (("FL", 65, 82), ("FR", 235, 82), ("RL", 65, 204), ("RR", 235, 204)):
            color = QtGui.QColor(WHEEL_COLORS[code])
            painter.setPen(QtGui.QPen(QtGui.QColor("#718296"), 2, QtCore.Qt.PenStyle.DashLine))
            painter.setBrush(QtGui.QColor("#111923"))
            painter.drawRoundedRect(QtCore.QRectF(x - 24, y - 32, 48, 64), 12, 12)
            painter.setPen(QtGui.QPen(color, 2))
            painter.setBrush(QtGui.QColor("#343a32"))
            painter.drawEllipse(QtCore.QPointF(x, y), 19, 19)
            painter.setBrush(color)
            painter.drawEllipse(QtCore.QPointF(x, y), 4, 4)
            label_x = 5 if code.endswith("L") else 254
            painter.setPen(color)
            painter.drawText(
                QtCore.QRectF(label_x, y - 10, 40, 22),
                QtCore.Qt.AlignmentFlag.AlignCenter, code,
            )
        painter.end()


class ElidedLabel(QtWidgets.QLabel):
    """Nhãn một dòng: hẹp thì cắt bằng "…", nên chiều cao không đổi dù chữ dài bao nhiêu.

    `text()` vẫn trả về chữ đầy đủ; chữ đầy đủ cũng hiện ở tooltip khi bị cắt."""

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self._full = ""
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        self.setText(text)

    def text(self) -> str:
        return self._full

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text
        self._elide()

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        shown = self.fontMetrics().elidedText(
            self._full, QtCore.Qt.TextElideMode.ElideRight, max(self.width(), 0))
        self.setToolTip(self._full if shown != self._full else "")
        super().setText(shown)


class MarkerChipRow(QtWidgets.QWidget):
    """Hàng chip marker: cao cố định, rộng không phụ thuộc số chip.

    Ít marker thì chip giữ cỡ đầy đủ. Nhiều marker thì chip thu nhỏ dần cho vừa hàng; quá nhiều
    thì chỉ vẽ một phần và gộp phần còn lại vào chip "+N" (marker xe luôn được giữ lại). Nhờ vậy
    dải MARKERS IN VIEW không đổi kích thước theo số marker và khung xem camera không bị giật."""

    HEIGHT = 39
    FULL_WIDTH = 51
    MIN_WIDTH = 24
    SPACING = 6
    OVERFLOW_WIDTH = 36
    FULL_FONT_PX = 19
    MIN_FONT_PX = 10
    # (nền, viền, chữ)
    _COLORS = {
        True: ("#103328", "#2ecc71", "#b8f4d0"),     # marker xe
        False: ("#33290b", "#f5c518", "#f7e3a1"),    # marker khác
    }
    _OVERFLOW_COLORS = ("#1c232c", "#5b6775", "#c3cbd6")

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        self.chips: list[QtWidgets.QLabel] = []     # mọi marker đang thấy, kể cả chip đang ẩn
        self._vehicle_id: int | None = None
        self._font_px = 0
        self._overflow = self._new_label("")
        self._overflow.setStyleSheet(self._style(self._OVERFLOW_COLORS, self.MIN_FONT_PX + 1))
        self._overflow.hide()

    def minimumSizeHint(self) -> QtCore.QSize:  # noqa: N802
        return QtCore.QSize(0, self.HEIGHT)

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802
        return QtCore.QSize(4 * self.FULL_WIDTH, self.HEIGHT)

    def set_markers(self, marker_ids, vehicle_id: int) -> None:
        for chip in self.chips:
            chip.hide()                  # deleteLater chỉ chạy ở vòng lặp sau: ẩn ngay để không vẽ chồng
            chip.setParent(None)
            chip.deleteLater()
        self.chips = []
        self._vehicle_id = vehicle_id
        for marker_id in marker_ids:
            chip = self._new_label(f"{marker_id:02d}")
            chip.setProperty("vehicle", marker_id == vehicle_id)
            chip.setProperty("marker_id", marker_id)
            self.chips.append(chip)
        self._font_px = 0                            # ép áp lại kiểu cho chip mới
        self._arrange()

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._arrange()

    def _new_label(self, text: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(text, self)
        label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        label.setFixedHeight(self.HEIGHT)
        return label

    @staticmethod
    def _style(colors: tuple[str, str, str], font_px: int) -> str:
        background, border, text = colors
        return (f"background: {background}; border: 1px solid {border}; border-radius: 6px; "
                f"color: {text}; font: 700 {font_px}px Consolas;")

    def _arrange(self) -> None:
        chips, width, spacing = self.chips, self.width(), self.SPACING
        if not chips:
            self._overflow.hide()
            return
        count = len(chips)
        fitted = (width - (count - 1) * spacing) / count
        if fitted >= self.MIN_WIDTH:
            chip_width = min(self.FULL_WIDTH, int(fitted))
            shown = list(range(count))
        else:
            chip_width = self.MIN_WIDTH
            room = width - self.OVERFLOW_WIDTH - spacing
            shown = self._pick(max(0, room // (chip_width + spacing)))
        font_px = max(self.MIN_FONT_PX,
                      round(self.FULL_FONT_PX * chip_width / self.FULL_WIDTH))
        if font_px != self._font_px:
            self._font_px = font_px
            for chip in chips:
                chip.setStyleSheet(self._style(self._COLORS[bool(chip.property("vehicle"))], font_px))
        hidden = count - len(shown)
        total = len(shown) * chip_width + max(0, len(shown) - 1) * spacing
        if hidden:
            total += (spacing if shown else 0) + self.OVERFLOW_WIDTH
        x = max(0, width - total)                    # dựa phải, như khi chưa có giới hạn
        visible = set(shown)
        for index, chip in enumerate(chips):
            if index in visible:
                chip.setGeometry(x, 0, chip_width, self.HEIGHT)
                chip.show()
                x += chip_width + spacing
            else:
                chip.hide()
        if hidden:
            self._overflow.setText(f"+{hidden}")
            self._overflow.setToolTip("Not shown: " + ", ".join(
                chips[i].text() for i in range(count) if i not in visible))
            self._overflow.setGeometry(x, 0, self.OVERFLOW_WIDTH, self.HEIGHT)
            self._overflow.show()
        else:
            self._overflow.hide()

    def _pick(self, capacity: int) -> list[int]:
        """Chỉ số các chip được vẽ khi chỉ có chỗ cho `capacity` chip; giữ chip marker xe."""
        count = len(self.chips)
        picked = list(range(min(capacity, count)))
        vehicle = next((i for i, chip in enumerate(self.chips) if chip.property("vehicle")), None)
        if picked and vehicle is not None and vehicle not in picked:
            picked[-1] = vehicle
        return sorted(picked)


class PageScrollArea(QtWidgets.QScrollArea):
    """`top` fills the visible height; `below` sits under it, reached by scrolling down."""

    TOP_MIN_HEIGHT = 520

    def __init__(self, top: QtWidgets.QWidget, below: QtWidgets.QWidget) -> None:
        super().__init__()
        self.top = top
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QtWidgets.QWidget()
        column = QtWidgets.QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        column.addWidget(top)
        column.addWidget(below)
        self.setWidget(page)
        self._fit_top()

    def _fit_top(self) -> None:
        self.top.setMinimumHeight(max(self.viewport().height(), self.TOP_MIN_HEIGHT))

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_top()


class RobotApp(QtWidgets.QMainWindow):
    motor_telemetry_received = QtCore.Signal(object, object)
    CAMERA_OPEN_TIMEOUT_S = 5.0
    CAMERA_FRAME_TIMEOUT_S = 3.0

    def __init__(self, config_dir: Path) -> None:
        super().__init__()
        self.config_dir = config_dir
        with (config_dir / "camera.yaml").open(encoding="utf-8") as stream:
            camera_config = yaml.safe_load(stream)
        marker = camera_config["aruco"]
        self.camera_worker: DemoCamera | LocalCameraWorker | None = None
        self.retiring_workers: list[LocalCameraWorker] = []
        self.demo_source: DemoCamera | None = None
        self.demo_mode = False
        self._real_pi_token: str | None = None
        self.camera_source: str | None = None
        self._real_calibration: FloorCalibration | None = None
        self.camera_phase = "offline"
        self.camera_opened_at = 0.0
        self.camera_last_frame_at = 0.0
        self.marker_id = int(marker["vehicle_marker_id"])
        self.dictionary = str(marker["dictionary"])
        offset_config = marker.get("marker_to_robot_center") or {}
        self.marker_offset = MarkerOffset(
            float(offset_config.get("forward_m", 0.0)),
            float(offset_config.get("left_m", 0.0)),
        )
        filter_config = PoseFilterConfig(**(camera_config.get("pose_filter") or {}))
        calibration_name = camera_config.get("calibration", {}).get("pi_homography_file")
        self.calibration_path = (
            config_dir / calibration_name if calibration_name else config_dir / "camera_homography_pi.npy"
        )
        self.calibration: FloorCalibration | None = None
        self.calibration_error: str | None = None
        if self.calibration_path.is_file():
            try:
                self.calibration = FloorCalibration.load(self.calibration_path)
            except (OSError, ValueError) as exc:
                self.calibration_error = str(exc)
        self.pose_estimator = PoseEstimator(
            self.marker_id, self.dictionary, self.calibration, self.marker_offset, filter_config
        )
        local_config = camera_config.get("local_camera") or {}
        self.local_device = int(local_config.get("device", 1))
        self.local_frame_timeout_s = float(local_config.get("frame_timeout_s", 2.0))
        self.local_reopen_interval_s = float(local_config.get("reopen_interval_s", 1.0))
        self.local_max_frame_gap_s = float(local_config.get("max_frame_gap_s", 0.5))
        self.local_lock_exposure_gain = bool(local_config.get("lock_exposure_gain", True))
        self.local_exposure = local_config.get("exposure")   # None: giữ giá trị camera tự chọn
        self.local_gain = local_config.get("gain")
        self.local_capture_factory = default_capture_factory   # tests thay bằng capture giả
        self.local_worker: LocalCameraWorker | None = None
        self.local_processor: PoseProcessor | None = None
        self.pose_stream = PoseStream()
        self.pose_rate = PoseRateTracker()
        self.pose_logger: PoseCsvLogger | None = None
        self.pi_port = PI_API_PORT
        self.pose_transport = None   # tests và DEMO thay bằng transport giả
        self._pose_credentials = ("", "")   # chụp lại ở luồng GUI; luồng xử lý không đọc widget
        self.demo_session_id: str | None = None
        self.pose_uplink = PoseUplink(self._pose_client)
        self.pose_log_dir = config_dir.parent / "test_data" / "runs"

        self.waypoints: list[Waypoint] = []
        self.corner_clicks: list[tuple[float, float]] = []
        self.check_points: list[CalibrationCheckPoint] = []
        self.calibrating = False
        self.checking_calibration = False
        self.pending_check_world: tuple[float, float] | None = None
        self.setWindowTitle("Autonomous Robot | PC Dashboard")
        self.resize(1500, 840)
        self.setMinimumSize(1180, 690)
        self.connection_service = ConnectionService(self)
        self.mission_service = ConnectionService(self)
        self._mission_busy = False
        self.command_service = ConnectionService(self)
        self._pi_connected = False
        self._pi_link_generation = 0
        self._motor_connected = False
        self.motor_status_service = ConnectionService(self)
        self.motor_status_service.finished.connect(self._on_motor_status_finished)
        self._motor_status_generation = 0
        self._motor_status_started_at = 0.0
        self.motor_status_timer = QtCore.QTimer(self)
        self.motor_status_timer.setInterval(MOTOR_STATUS_POLL_MS)
        self.motor_status_timer.timeout.connect(self._poll_motor_status)
        self.motor_status_expiry = QtCore.QTimer(self)
        self.motor_status_expiry.setSingleShot(True)
        self.motor_status_expiry.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self.motor_status_expiry.timeout.connect(self._expire_motor_status)
        self._command_busy = False
        self._command_unconfirmed = False
        self.telemetry_service = ConnectionService(self)
        self.telemetry_service.finished.connect(self._on_motor_telemetry_finished)
        self._telemetry_epoch = 0
        self._telemetry_unsupported = False
        self._telemetry_seen_ids: set[int] = set()
        self._telemetry_deadline: float | None = None
        self._closing = False
        self.telemetry_timer = QtCore.QTimer(self)
        self.telemetry_timer.setInterval(MOTOR_TELEMETRY_POLL_MS)
        self.telemetry_timer.timeout.connect(self._poll_motor_telemetry)
        self.telemetry_expiry_timer = QtCore.QTimer(self)
        self.telemetry_expiry_timer.setSingleShot(True)
        self.telemetry_expiry_timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self.telemetry_expiry_timer.timeout.connect(self._expire_motor_telemetry)
        self.mission_report_dir = config_dir.parent / "mission_reports"
        self.mission_report_service = ConnectionService(self)
        self.mission_report_service.finished.connect(self._on_mission_reports_finished)
        self.mission_report_timer = QtCore.QTimer(self)
        self.mission_report_timer.setInterval(MISSION_REPORT_POLL_MS)
        self.mission_report_timer.timeout.connect(self._poll_mission_reports)
        self._build_ui()
        # The table reads the folder, so it must not depend on the Pi link: a link that drops
        # for a moment, or a report saved by the command-line tool, still shows up.
        self.mission_history_timer = QtCore.QTimer(self)
        self.mission_history_timer.setInterval(MISSION_HISTORY_SCAN_MS)
        self.mission_history_timer.timeout.connect(self._scan_mission_history)
        self.mission_history_timer.start()
        self.pi_link.host_edit.textChanged.connect(self._remember_pose_credentials)
        self.pi_link.token_edit.textChanged.connect(self._remember_pose_credentials)
        self._remember_pose_credentials()
        self._pose_credentials_timer = QtCore.QTimer(self)     # gõ xong mới áp dụng: tránh UNAUTHORIZED chớp
        self._pose_credentials_timer.setSingleShot(True)
        self._pose_credentials_timer.setInterval(POSE_CREDENTIALS_DEBOUNCE_MS)
        self._pose_credentials_timer.timeout.connect(self._apply_pose_credentials)
        self.motor_telemetry_received.connect(
            self._on_motor_telemetry_received, QtCore.Qt.ConnectionType.QueuedConnection
        )
        self.frame_timer = QtCore.QTimer(self)
        self.frame_timer.setInterval(40)
        self.frame_timer.timeout.connect(self._poll_camera)
        self.frame_timer.start()
        if self.calibration_error:
            self._set_status(f"Calibration could not be loaded: {self.calibration_error}")

    def _build_ui(self) -> None:
        central = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)
        self.setCentralWidget(central)

        header = QtWidgets.QFrame()
        header.setObjectName("panel")
        header_row = QtWidgets.QHBoxLayout(header)
        title = QtWidgets.QLabel("AUTONOMOUS ROBOT  /  PC DASHBOARD")
        title.setObjectName("title")
        self.camera_state = QtWidgets.QLabel("CAMERA OFFLINE")
        self.camera_state.setStyleSheet("color: #e5484d; font-weight: 700;")
        self.motor_state = QtWidgets.QLabel()
        header_row.addWidget(title)
        header_row.addStretch()
        self.pi_state = QtWidgets.QLabel("PI LINK: NOT TESTED")
        self.pi_state.setStyleSheet("color: #8b97a6; font-weight: 700;")
        self.pose_link_state = QtWidgets.QLabel("POSE LINK: OFF")
        self.pose_link_state.setStyleSheet("color: #8b97a6; font-weight: 700;")
        header_row.addWidget(self.camera_state)
        header_row.addSpacing(20)
        header_row.addWidget(self.pose_link_state)
        header_row.addSpacing(20)
        header_row.addWidget(self.pi_state)
        header_row.addSpacing(20)
        header_row.addWidget(self.motor_state)
        root.addWidget(header)

        body = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)
        self.setup_scroll = QtWidgets.QScrollArea()
        self.setup_scroll.setWidgetResizable(True)
        self.setup_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        setup_panel = self._build_setup_panel()
        self.setup_scroll.setWidget(setup_panel)
        self.setup_scroll.setMinimumWidth(
            max(setup_panel.minimumWidth(), setup_panel.minimumSizeHint().width())
            + self.setup_scroll.verticalScrollBar().sizeHint().width()
            + 2 * self.setup_scroll.frameWidth()
        )
        body.addWidget(self.setup_scroll)
        camera_panel = self._build_camera_panel()
        # Cột giữa cuộn dọc khi cửa sổ thấp: khung camera (>= 340 px) cộng bảng lịch sử (>= 380 px)
        # cao hơn một màn hình nhỏ, và ảnh đường đi không được bị cắt.
        self.camera_scroll = QtWidgets.QScrollArea()
        self.camera_scroll.setWidgetResizable(True)
        self.camera_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.camera_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.camera_scroll.setWidget(camera_panel)
        self.camera_scroll.setMinimumWidth(
            camera_panel.minimumWidth() + self.camera_scroll.verticalScrollBar().sizeHint().width())
        body.addWidget(self.camera_scroll)
        motor_panel = self._build_motor_panel()
        self.motor_scroll = QtWidgets.QScrollArea()
        self.motor_scroll.setWidgetResizable(True)
        self.motor_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.motor_scroll.setWidget(motor_panel)
        # Include hidden demo controls in the width calculation so toggling demo
        # does not push the content outside the viewport.
        self.demo_links.show()
        self.motor_scroll.setMinimumWidth(
            max(motor_panel.minimumWidth(), motor_panel.minimumSizeHint().width())
            + self.motor_scroll.verticalScrollBar().sizeHint().width()
            + 2 * self.motor_scroll.frameWidth()
        )
        self.demo_links.hide()
        body.addWidget(self.motor_scroll)
        self._on_motor_link_state(None)
        body.setStretchFactor(0, 0)
        body.setStretchFactor(1, 1)
        body.setStretchFactor(2, 0)
        body.setSizes([315, 850, 315])
        # Lịch sử mission nằm dưới cả ba cột (rộng hết cửa sổ) và mặc định nằm ngoài màn hình:
        # ba cột chiếm vừa đúng cửa sổ, kéo xuống mới thấy lịch sử.
        self.mission_history = MissionHistoryPanel(self.mission_report_dir)
        self.page_scroll = PageScrollArea(body, self.mission_history)
        root.addWidget(self.page_scroll, 1)

        self.status_label = QtWidgets.QLabel("Ready. Connect to Pi or start demo.")
        self.status_label.setObjectName("muted")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

    def _build_setup_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QFrame()
        panel.setObjectName("panel")
        panel.setMinimumWidth(280)
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setSpacing(10)
        layout.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)

        camera_box = QtWidgets.QGroupBox("CAMERA")
        camera_layout = QtWidgets.QVBoxLayout(camera_box)
        camera_row = QtWidgets.QHBoxLayout()
        self.open_camera_button = QtWidgets.QPushButton("Open CAMERA")
        self.open_camera_button.setProperty("role", "primary")
        self.open_camera_button.clicked.connect(self.open_local_camera)
        close_button = QtWidgets.QPushButton("Close")
        close_button.clicked.connect(self.close_camera)
        camera_row.addWidget(self.open_camera_button)
        camera_row.addWidget(close_button)
        camera_layout.addLayout(camera_row)
        demo_row = QtWidgets.QHBoxLayout()
        self.demo_button = QtWidgets.QPushButton("Start demo")
        self.demo_button.clicked.connect(self.start_demo)
        self.hide_marker_checkbox = QtWidgets.QCheckBox("Hide marker")
        self.hide_marker_checkbox.setEnabled(False)
        self.hide_marker_checkbox.toggled.connect(self._toggle_demo_marker)
        self.jump_button = QtWidgets.QPushButton("Inject jump")
        self.jump_button.setEnabled(False)
        self.jump_button.clicked.connect(self._inject_demo_jump)
        demo_row.addWidget(self.demo_button)
        demo_row.addWidget(self.hide_marker_checkbox)
        demo_row.addWidget(self.jump_button)
        camera_layout.addLayout(demo_row)
        layout.addWidget(camera_box)

        self.pi_link = ConnectionPanel(self.connection_service)
        self.pi_link.link_state_changed.connect(self._on_pi_link_state)
        self.pi_link.manual_ping_succeeded.connect(self._retry_unsupported_telemetry)
        self.pi_link.status_message.connect(self._set_status)
        self.pi_link.host_edit.textChanged.connect(self._on_pi_credentials_changed)
        self.pi_link.token_edit.textChanged.connect(self._on_pi_credentials_changed)
        layout.addWidget(self.pi_link)

        calibration_box = QtWidgets.QGroupBox("FLOOR CALIBRATION")
        calibration_layout = QtWidgets.QVBoxLayout(calibration_box)
        dimensions = QtWidgets.QHBoxLayout()
        self.floor_width = self._number(2.0, 0.01, 1000, " m")
        self.floor_height = self._number(1.5, 0.01, 1000, " m")
        dimensions.addWidget(QtWidgets.QLabel("Width"))
        dimensions.addWidget(self.floor_width)
        dimensions.addWidget(QtWidgets.QLabel("Height"))
        dimensions.addWidget(self.floor_height)
        calibration_layout.addLayout(dimensions)
        calibration_button = QtWidgets.QPushButton("Select 4 floor corners")
        calibration_button.clicked.connect(self.begin_calibration)
        calibration_layout.addWidget(calibration_button)
        hint = QtWidgets.QLabel("Click: top-left → top-right → bottom-right → bottom-left.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        calibration_layout.addWidget(hint)
        offset_hint = QtWidgets.QLabel(
            f"Marker → centre: forward {self.marker_offset.forward_m:+.3f} m, "
            f"left {self.marker_offset.left_m:+.3f} m (camera.yaml)"
        )
        offset_hint.setObjectName("muted")
        offset_hint.setWordWrap(True)
        calibration_layout.addWidget(offset_hint)

        check_title = QtWidgets.QLabel("INDEPENDENT GRID CHECK")
        check_title.setObjectName("sectionTitle")
        calibration_layout.addWidget(check_title)
        check_row = QtWidgets.QHBoxLayout()
        self.check_world_x = self._number(0.0, -1000, 1000, " m")
        self.check_world_y = self._number(0.0, -1000, 1000, " m")
        check_row.addWidget(QtWidgets.QLabel("X"))
        check_row.addWidget(self.check_world_x)
        check_row.addWidget(QtWidgets.QLabel("Y"))
        check_row.addWidget(self.check_world_y)
        calibration_layout.addLayout(check_row)
        check_button = QtWidgets.QPushButton("Click measured point on image")
        check_button.clicked.connect(self.begin_calibration_check)
        calibration_layout.addWidget(check_button)
        check_actions = QtWidgets.QHBoxLayout()
        clear_button = QtWidgets.QPushButton("Clear checks")
        clear_button.clicked.connect(self.clear_calibration_checks)
        export_button = QtWidgets.QPushButton("Export errors CSV")
        export_button.clicked.connect(self.export_calibration_checks)
        check_actions.addWidget(clear_button)
        check_actions.addWidget(export_button)
        calibration_layout.addLayout(check_actions)
        self.check_report_label = QtWidgets.QLabel("0 check points · use ≥9 across the floor")
        self.check_report_label.setObjectName("muted")
        self.check_report_label.setWordWrap(True)
        calibration_layout.addWidget(self.check_report_label)
        layout.addWidget(calibration_box)

        path_box = QtWidgets.QGroupBox("WAYPOINTS")
        path_layout = QtWidgets.QVBoxLayout(path_box)
        hint = QtWidgets.QLabel("Click the calibrated camera image to add a point.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        path_layout.addWidget(hint)
        speed_row = QtWidgets.QHBoxLayout()
        speed_row.addWidget(QtWidgets.QLabel("Target speed"))
        self.target_speed = self._number(0.15, 0.01, 10, " m/s")
        speed_row.addWidget(self.target_speed)
        path_layout.addLayout(speed_row)
        self.path_list = QtWidgets.QListWidget()
        self.path_list.setMinimumHeight(150)
        path_layout.addWidget(self.path_list, 1)
        row = QtWidgets.QHBoxLayout()
        for label, callback in (
            ("Load CSV", self.load_path),
            ("Save CSV", self.save_path),
            ("Delete", self.delete_waypoint),
            ("Clear", self.clear_waypoints),
        ):
            button = QtWidgets.QPushButton(label)
            button.clicked.connect(callback)
            row.addWidget(button)
        path_layout.addLayout(row)
        self.send_mission_button = QtWidgets.QPushButton("Send mission")
        self.send_mission_button.setEnabled(False)
        self.send_mission_button.setToolTip("Requires PI LINK: CONNECTED.")
        self.send_mission_button.clicked.connect(self.send_mission)
        path_layout.addWidget(self.send_mission_button)
        self.mission_status = QtWidgets.QLabel()
        self.mission_status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.mission_status.setWordWrap(True)
        self.mission_status.setObjectName("muted")
        path_layout.addWidget(self.mission_status)
        self.mission_service.busy_changed.connect(self._set_mission_busy)
        self.mission_service.finished.connect(self._on_mission_finished)
        layout.addWidget(path_box, 1)
        return panel

    def _build_camera_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QFrame()
        panel.setObjectName("panel")
        panel.setMinimumWidth(460)
        layout = QtWidgets.QVBoxLayout(panel)
        title = QtWidgets.QLabel("CAMERA  /  ARENA VIEW")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        self.camera_view = CameraView()
        self.camera_view.clicked.connect(self._on_preview_click)
        layout.addWidget(self.camera_view, 1)
        self.marker_strip = QtWidgets.QFrame()
        self.marker_strip.setObjectName("panel")
        # Cao cố định theo nội dung một dòng + hàng chip cao cố định: số marker không đổi được
        # kích thước dải này, nên khung xem camera (phần còn lại của cột) không bị giật.
        self.marker_strip.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        strip_row = QtWidgets.QHBoxLayout(self.marker_strip)
        strip_text = QtWidgets.QVBoxLayout()
        strip_title = QtWidgets.QLabel("MARKERS IN VIEW")
        strip_title.setObjectName("sectionTitle")
        self.marker_detail = ElidedLabel("No marker in view.")
        self.marker_detail.setObjectName("muted")
        strip_text.addWidget(strip_title)
        strip_text.addWidget(self.marker_detail)
        strip_row.addLayout(strip_text, 2)
        self.marker_chip_row = MarkerChipRow()
        self._marker_key: tuple | None = None
        strip_row.addWidget(self.marker_chip_row, 3)
        self.marker_strip.hide()
        layout.addWidget(self.marker_strip)
        self.pose_label = QtWidgets.QLabel("POSE  —  waiting for camera")
        self.pose_label.setObjectName("value")
        self.pose_label.setWordWrap(True)
        layout.addWidget(self.pose_label)
        self.pose_rate_label = QtWidgets.QLabel("POSE STREAM  /  0.0 Hz  /  valid 0/0")
        self.pose_rate_label.setObjectName("muted")
        layout.addWidget(self.pose_rate_label)
        self.pose_event_label = QtWidgets.QLabel("LAST POSE EVENT  /  —")
        self.pose_event_label.setObjectName("muted")
        layout.addWidget(self.pose_event_label)
        self.pose_link_detail = QtWidgets.QLabel("POSE LINK  /  no camera session")
        self.pose_link_detail.setObjectName("muted")
        self.pose_link_detail.setWordWrap(True)
        layout.addWidget(self.pose_link_detail)
        self.pose_log_label = QtWidgets.QLabel("POSE LOG  /  waiting for camera")
        self.pose_log_label.setObjectName("muted")
        self.pose_log_label.setWordWrap(True)
        layout.addWidget(self.pose_log_label)
        return panel

    @property
    def marker_chips(self) -> list[QtWidgets.QLabel]:
        """Chip của mọi marker đang thấy (chip không đủ chỗ vẽ chỉ bị ẩn, vẫn có trong danh sách)."""
        return self.marker_chip_row.chips

    def _show_markers(self, markers, vehicle_id: int) -> None:
        """Liệt kê mọi marker đang thấy; chỉ dựng lại khi danh sách đổi (khung đến ~30 Hz)."""
        key = (vehicle_id, tuple(sorted(marker.marker_id for marker in markers)))
        if key == self._marker_key:
            return
        self._marker_key = key
        self.marker_chip_row.set_markers(key[1], vehicle_id)
        ids = key[1]
        if not ids:
            self.marker_detail.setText("No marker in view.")
        elif vehicle_id in ids:
            others = len(ids) - 1
            self.marker_detail.setText(
                f"Vehicle marker {vehicle_id} in view" + (f" + {others} other" if others else ""))
        else:
            self.marker_detail.setText(
                f"Vehicle marker {vehicle_id} not in view, {len(ids)} other")

    def _clear_markers(self) -> None:
        self._marker_key = None
        self._show_markers((), self.pose_estimator.marker_id)
        self._marker_key = None
        self.marker_strip.hide()

    def _build_motor_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QFrame()
        panel.setObjectName("panel")
        panel.setMinimumWidth(285)
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)
        title = QtWidgets.QLabel("ROBOT MOTION  /  MOTORS")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        self.motor_canvas = MotorCanvas()
        layout.addWidget(self.motor_canvas)
        self.motor_pose = QtWidgets.QLabel("Camera pose: waiting for marker")
        self.motor_pose.setObjectName("muted")
        self.motor_pose.setWordWrap(True)
        layout.addWidget(self.motor_pose)

        cards = QtWidgets.QGridLayout()
        rear_speed_title = QtWidgets.QLabel("REAR WHEEL SPEED (m/s)")
        rear_speed_title.setObjectName("sectionTitle")
        layout.addWidget(rear_speed_title)
        wheel_codes: tuple[WheelCode, ...] = ("RL", "RR")
        self.motor_value_labels: dict[WheelCode, QtWidgets.QLabel] = {}
        self.motor_note_labels: dict[WheelCode, QtWidgets.QLabel] = {}
        for index, code in enumerate(wheel_codes):
            card = QtWidgets.QFrame()
            card.setStyleSheet(
                f"QFrame {{ background: #0f1318; border: 1px solid {COLOR_BORDER}; "
                f"border-left: 4px solid {WHEEL_COLORS[code]}; border-radius: 4px; }}"
                "QLabel { border: none; background: transparent; }"
            )
            card_layout = QtWidgets.QVBoxLayout(card)
            card_layout.setContentsMargins(8, 6, 8, 6)
            wheel_label = QtWidgets.QLabel(code)
            wheel_label.setStyleSheet(f"color: {WHEEL_COLORS[code]}; font-weight: 700;")
            value = QtWidgets.QLabel("—")
            value.setStyleSheet("font: 700 20px Consolas;")
            value.setWordWrap(True)
            note = QtWidgets.QLabel("No telemetry")
            note.setObjectName("muted")
            self.motor_value_labels[code] = value
            self.motor_note_labels[code] = note
            card_layout.addWidget(wheel_label)
            card_layout.addWidget(value)
            card_layout.addWidget(note)
            cards.addWidget(card, index // 2, index % 2)
        layout.addLayout(cards)
        self.motor_telemetry_status = QtWidgets.QLabel()
        self.motor_telemetry_status.setWordWrap(True)
        layout.addWidget(self.motor_telemetry_status)

        controls = QtWidgets.QGroupBox("ROBOT COMMANDS")
        controls_layout = QtWidgets.QVBoxLayout(controls)
        buttons = QtWidgets.QHBoxLayout()
        self.robot_command_buttons: dict[str, QtWidgets.QPushButton] = {}
        for name in ROBOT_COMMANDS:
            button = QtWidgets.QPushButton(name)
            self.robot_command_buttons[name] = button
            button.clicked.connect(lambda checked=False, command=name: self._send_command(command))
            if name == "STOP":
                button.setProperty("role", "danger")
            buttons.addWidget(button)
        controls_layout.addLayout(buttons)
        self.command_status = QtWidgets.QLabel("Connect PI LINK and MOTOR LINK to send commands.")
        self.command_status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.command_status.setWordWrap(True)
        controls_layout.addWidget(self.command_status)
        self.command_service.busy_changed.connect(self._set_command_busy)
        self.command_service.finished.connect(self._on_command_finished)
        self.demo_links = QtWidgets.QGroupBox("DEMO PI")
        demo_links_layout = QtWidgets.QVBoxLayout(self.demo_links)
        self.demo_pi_up = QtWidgets.QCheckBox("Pi responds to Test connection")
        self.demo_motor_up = QtWidgets.QCheckBox("STM32 heartbeat acknowledged")
        self.demo_motor_up.setToolTip("Select after Test connection reports CONNECTED.")
        self.demo_pi_up.toggled.connect(self._set_demo_ping_available)
        self.demo_motor_up.toggled.connect(self._set_demo_motor_available)
        for checkbox in (self.demo_pi_up, self.demo_motor_up):
            demo_links_layout.addWidget(checkbox)
        scenario_label = QtWidgets.QLabel("Kết quả HTTP mô phỏng")
        self.demo_command_scenario = QtWidgets.QComboBox()
        scenario_label.setBuddy(self.demo_command_scenario)
        self.demo_command_scenario.addItem("Chấp nhận lệnh (202)", 202)
        self.demo_command_scenario.addItem("Từ chối lệnh (403)", 403)
        self.demo_command_scenario.addItem("Chưa có endpoint (404)", 404)
        self.demo_command_scenario.currentIndexChanged.connect(self._set_demo_command_status)
        demo_links_layout.addWidget(scenario_label)
        demo_links_layout.addWidget(self.demo_command_scenario)
        telemetry_label = QtWidgets.QLabel("Telemetry mô phỏng")
        self.demo_telemetry_scenario = QtWidgets.QComboBox()
        telemetry_label.setBuddy(self.demo_telemetry_scenario)
        for label, scenario in (
            ("Tốc độ có dấu (m/s)", "normal"), ("RR đứng yên (0 m/s)", "zero"),
            ("Chỉ có số đo RL/RR", "rear_only"),
            ("Chưa có mẫu (204)", "empty"), ("Mẫu quá hạn", "stale"),
            ("Chưa hỗ trợ (404)", "unsupported"),
        ):
            self.demo_telemetry_scenario.addItem(label, scenario)
        self.demo_telemetry_scenario.currentIndexChanged.connect(self._set_demo_telemetry_scenario)
        demo_links_layout.addWidget(telemetry_label)
        demo_links_layout.addWidget(self.demo_telemetry_scenario)
        self.demo_links.hide()
        controls_layout.addWidget(self.demo_links)
        layout.addWidget(controls)
        layout.addStretch()
        return panel

    @staticmethod
    def _number(value: float, minimum: float, maximum: float, suffix: str) -> QtWidgets.QDoubleSpinBox:
        widget = QtWidgets.QDoubleSpinBox()
        widget.setRange(minimum, maximum)
        widget.setDecimals(3)
        widget.setSingleStep(0.05)
        widget.setValue(value)
        widget.setSuffix(suffix)
        return widget

    def _remember_pose_credentials(self) -> None:
        self._pose_credentials = self.pi_link.credentials()
        timer = getattr(self, "_pose_credentials_timer", None)
        if timer is not None:
            timer.start()

    def _apply_pose_credentials(self) -> None:
        """Bộ gửi pose đang mở dùng IP/token mới từ mẫu kế tiếp (cùng phiên camera, cùng seq)."""
        self._pose_credentials_timer.stop()
        self._pose_credentials = self.pi_link.credentials()
        self.pose_uplink.credentials_changed()

    def _pose_client(self) -> PiHttpClient | None:
        host, token = self._pose_credentials
        if self.demo_mode:
            host = host or "demo-pi"
        if not host or not token:
            return None
        transport = self.connection_service.transport if self.demo_mode else self.pose_transport
        return PiHttpClient(host, self.pi_port, token, transport=transport)

    _POSE_LINK_COLORS = {
        "SENDING": "#2ecc71", "IDLE": "#68a9ff", "RETRYING": "#f5c518",
        "NOT CONFIGURED": "#f5c518", "SUPERSEDED": "#e5484d", "UNAUTHORIZED": "#e5484d",
    }

    def _refresh_pose_link(self) -> None:
        status = self.pose_uplink.status()
        text = f"POSE LINK: {status.state}"
        if self.pose_link_state.text() != text:
            color = self._POSE_LINK_COLORS.get(status.state, COLOR_MUTED)
            self.pose_link_state.setText(text)
            self.pose_link_state.setStyleSheet(f"color: {color}; font-weight: 700;")
        detail = f"POSE LINK  /  {status.detail}"
        if self.pose_link_detail.text() != detail:
            self.pose_link_detail.setText(detail)

    def _set_status(self, message: str) -> None:
        self.status_label.setText(message)

    def _on_pi_link_state(self, level: str, text: str) -> None:
        color = {"ok": "#2ecc71", "warn": "#f5c518"}.get(level, "#e5484d")
        self.pi_state.setText(f"PI LINK: {text}")
        self.pi_state.setStyleSheet(f"color: {color}; font-weight: 700;")
        was_connected = self._pi_connected
        self._pi_connected = level == "ok" and text == "CONNECTED"
        self._update_mission_button()
        if was_connected and not self._pi_connected:
            self._stop_motor_status()
            self.mission_report_timer.stop()
            if self._command_busy:
                self._command_unconfirmed = True
                self.command_status.setText("Chưa xác nhận")
            self._on_motor_link_state(False)
        elif self._pi_connected and not was_connected:
            self._pi_link_generation += 1
            self._telemetry_seen_ids.clear()
        # Selections made while disconnected are not replayed as new signals.
        if self._pi_connected != was_connected:
            with QtCore.QSignalBlocker(self.demo_motor_up):
                self.demo_motor_up.setChecked(False)
            if isinstance(self.motor_status_service.transport, DemoPiTransport):
                self.motor_status_service.transport.motor_online = False
        if self._pi_connected and not was_connected:
            self.motor_status_timer.start()
            if not self.demo_mode:
                self.mission_report_timer.start()
                self._poll_mission_reports()
        self._update_robot_commands()
        self._sync_motor_telemetry_polling()

    def _retry_unsupported_telemetry(self) -> None:
        if self._pi_connected and self._telemetry_unsupported:
            self._telemetry_unsupported = False
            self.motor_telemetry_status.clear()
        self._sync_motor_telemetry_polling()

    def _on_pi_credentials_changed(self) -> None:
        self._motor_status_generation += 1
        self._reset_motor_telemetry()
        self._telemetry_seen_ids.clear()
        if not self.demo_mode and self._pi_connected:
            self._on_pi_link_state("warn", "NOT TESTED")
        self._sync_motor_telemetry_polling()

    def _poll_motor_status(self) -> None:
        if self._closing or not self._pi_connected:
            return
        if self.motor_status_service.submit(
            str(self._motor_status_generation), *self.pi_link.credentials(),
            lambda client: client.read_status(timeout=(0.35, 0.65)),
        ):
            self._motor_status_started_at = time.monotonic()

    def _poll_mission_reports(self) -> None:
        """Save the reports of missions the Pi has finished; no widget shows them yet."""
        host, token = self.pi_link.credentials()
        if self._closing or not self._pi_connected or self.demo_mode or not (host and token.strip()):
            return
        directory = self.mission_report_dir
        self.mission_report_service.submit(
            "mission-reports", host, token, lambda client: sync_mission_reports(client, directory)
        )

    def _scan_mission_history(self) -> None:
        """Show report folders that appeared on disk (any source), whatever the Pi link says."""
        if not self._closing:
            self.mission_history.refresh()

    @QtCore.Slot(str, str, object, object)
    def _on_mission_reports_finished(self, _operation, _host, reply, error) -> None:
        if self._closing or error is not None or not isinstance(reply, SyncResult):
            return      # a Pi without the route, a wrong token or no network: try again later
        for run_id, reason in reply.failed.items():
            logging.getLogger(__name__).warning("Mission report %s not saved: %s", run_id, reason)
        if reply.saved:
            new = self.mission_history.refresh()
            self._set_status(summary_line(new[0]) if new
                             else f"Mission report saved: {', '.join(reply.saved)}")

    def _stop_motor_status(self) -> None:
        self._motor_status_generation += 1
        self.motor_status_timer.stop()
        self.motor_status_expiry.stop()

    def _expire_motor_status(self) -> None:
        if self._pi_connected and self._motor_connected:
            self._on_motor_link_state(False)

    @QtCore.Slot(str, str, object, object)
    def _on_motor_status_finished(self, generation, _host, reply, error) -> None:
        if self._closing or not self._pi_connected or generation != str(self._motor_status_generation):
            return
        if error is not None:
            if error.kind == "unauthorized":
                self.motor_status_expiry.stop()
                self._expire_motor_status()
            return
        if (time.monotonic() - self._motor_status_started_at) * 1000 >= MOTOR_STATUS_MAX_AGE_MS:
            return
        self.motor_status_expiry.start(MOTOR_STATUS_MAX_AGE_MS)
        online = reply.data["motor_link"]["online"]
        if online != self._motor_connected or self.motor_state.text() == "MOTOR LINK: UNAVAILABLE":
            self._on_motor_link_state(online)
    def _on_motor_link_state(
        self, connected: bool | None, *, link_generation: int | None = None
    ) -> None:
        if link_generation is not None and link_generation != self._pi_link_generation:
            return
        if connected and not self._pi_connected:
            return
        text, color = {
            None: ("UNAVAILABLE", "#f5c518"),
            False: ("DISCONNECTED", "#e5484d"),
            True: ("CONNECTED", "#2ecc71"),
        }[connected]
        self.motor_state.setText(f"MOTOR LINK: {text}")
        self.motor_state.setStyleSheet(f"color: {color}; font-weight: 700;")
        self._motor_connected = connected is True
        if not self._motor_connected:
            self._reset_motor_telemetry()
        elif self._telemetry_unsupported:
            self.motor_telemetry_status.setText("Telemetry chưa được hỗ trợ")
        self._sync_motor_telemetry_polling()
        self._update_robot_commands()

    @QtCore.Slot(object, object)
    def _on_motor_telemetry_received(
        self, sample: MotorTelemetrySample, link_generation: int | None = None
    ) -> None:
        # Future Pi receivers emit motor_telemetry_received(sample, generation) from
        # their own worker, separate from ping, mission and command requests.
        # Only the rear wheels have encoders. Omit a key or use None for a missing reading.
        if not self._pi_connected or not self._motor_connected:
            return
        if link_generation is not None and link_generation != self._pi_link_generation:
            return
        self._display_motor_telemetry(sample if isinstance(sample, Mapping) else {})

    def _display_motor_telemetry(self, sample: Mapping[WheelCode, object]) -> None:
        for code, label in self.motor_value_labels.items():
            value = sample.get(code)
            text = None
            if type(value) in (int, float):
                try:
                    number = float(value)
                except OverflowError:
                    number = math.inf
                if math.isfinite(number):
                    # Wire resolution is 1 mm/s; "+ 0.0" turns -0.0 into 0.0.
                    text = f"{round(number, 3) + 0.0:.3f} m/s"
            label.setText(text if text is not None else "—")
            self.motor_note_labels[code].setText("" if text is not None else "No telemetry")

    def _motor_telemetry_can_poll(self) -> bool:
        host, token = self.pi_link.credentials()
        return (
            not self._closing and self._pi_connected and self._motor_connected
            and bool((host or self.demo_mode) and token.strip())
            and not self._telemetry_unsupported
        )

    def _sync_motor_telemetry_polling(self) -> None:
        if self._motor_telemetry_can_poll():
            if not self.telemetry_timer.isActive():
                self.telemetry_timer.start()
        else:
            self.telemetry_timer.stop()

    def _clear_motor_telemetry(self, message: str = "") -> None:
        self._telemetry_deadline = None
        self.telemetry_expiry_timer.stop()
        self._display_motor_telemetry({})
        self.motor_telemetry_status.setText(message)

    def _reset_motor_telemetry(self) -> None:
        self._telemetry_epoch += 1
        self._clear_motor_telemetry()

    def _poll_motor_telemetry(self) -> None:
        if self._motor_telemetry_can_poll():
            host, token = self.pi_link.credentials()
            self.telemetry_service.submit(
                str(self._telemetry_epoch), host, token, PiHttpClient.read_motor_telemetry,
            )

    def _expire_motor_telemetry(self) -> None:
        if self._telemetry_deadline is not None:
            remaining = self._telemetry_deadline - time.monotonic()
            if remaining <= 0:
                self._clear_motor_telemetry("Telemetry quá hạn")
            else:
                self.telemetry_expiry_timer.start(math.ceil(remaining * 1000))

    def _on_motor_telemetry_finished(
        self, operation: str, _host: str, reply: MotorTelemetryReply | None, error: PiError | None,
    ) -> None:
        if operation != str(self._telemetry_epoch) or not self._motor_telemetry_can_poll():
            return
        if error is not None:
            if error.detail == "HTTP 404":
                self._telemetry_unsupported = True
                self._sync_motor_telemetry_polling()
                self._clear_motor_telemetry("Telemetry chưa được hỗ trợ")
            elif error.kind == "unauthorized":
                self._clear_motor_telemetry("Xác thực telemetry thất bại (HTTP 401)")
            else:
                self._clear_motor_telemetry("Không đọc được telemetry")
            return
        assert reply is not None
        reading = reply.reading
        if reading is None:
            self._clear_motor_telemetry()
            return
        if reading.sample_id in self._telemetry_seen_ids:
            return
        self._telemetry_seen_ids.add(reading.sample_id)
        self._telemetry_deadline = reading.sampled_at + MOTOR_TELEMETRY_MAX_AGE_MS / 1000
        if self._telemetry_deadline <= time.monotonic():
            self._clear_motor_telemetry("Telemetry quá hạn")
            return
        self.motor_telemetry_status.clear()
        self._on_motor_telemetry_received(reading.speed_mps, self._pi_link_generation)
        self._expire_motor_telemetry()

    def _update_robot_commands(self) -> None:
        enabled = self._pi_connected and self._motor_connected and not self._command_busy
        for button in self.robot_command_buttons.values():
            button.setEnabled(enabled)

    def _set_command_busy(self, busy: bool) -> None:
        self._command_busy = busy
        self.demo_command_scenario.setEnabled(not busy)
        self._update_robot_commands()

    def _send_command(self, command: str) -> None:
        if not self.robot_command_buttons[command].isEnabled():
            return
        credentials = self._write_credentials(self.command_status)
        if credentials is None:
            return
        host, token = credentials
        if self.command_service.submit(
            command, host, token, lambda client: client.send_command(command)
        ):
            self._command_unconfirmed = False
            self.command_status.setText(f"Sending {command}…")

    def _on_command_finished(
        self, command: str, _host: str, reply: PiReply | None, error: PiError | None
    ) -> None:
        if self._command_unconfirmed:
            return
        if error is None:
            assert reply is not None
            state = reply.data.get("state")
            if state == "executed":
                message = f"STM32 đã xử lý STOP (seq={reply.data['seq']}, ACK_MOTOR)."
            elif state == "unconfirmed":
                evidence = "STM32 đã nhận frame (ACK_UART)." if reply.data.get("frame_ack") else ""
                message = f"STOP: Chưa xác nhận. {evidence}".strip()
            elif state == "failed":
                message = f"STOP: Pi báo lỗi UART ({reply.data.get('error')}). Chưa xác nhận."
            else:
                message = f"Pi accepted {command} (HTTP {reply.status_code})."
        elif error.kind in _WRITE_AUTH_ERRORS:
            message = f"{command}: {_WRITE_AUTH_ERRORS[error.kind]}."
        elif error.detail == "HTTP 404":
            message = f"{command}: Pi command endpoint unavailable (HTTP 404)."
        elif error.kind in {"timeout", "unreachable"}:
            detail = "request timed out" if error.kind == "timeout" else "cannot reach Pi"
            message = f"{command}: Chưa xác nhận ({detail})."
        else:
            reason = {
                "bad_request": "Pi rejected the command",
                "bad_response": "Pi rejected the command",
                "server_error": "Pi server error",
            }.get(error.kind, "request failed")
            detail = f" ({error.detail})" if error.detail else ""
            message = f"{command}: {reason}{detail}."
        if (self.demo_mode or (reply is not None and reply.data.get("simulated") is True)
                or (error is not None and error.simulated)):
            message = f"Simulated · {message}"
        self.command_status.setText(message)

    def _set_demo_ping_available(self, checked: bool) -> None:
        transport = self.connection_service.transport
        if isinstance(transport, DemoPiTransport):
            transport.ping_available = checked

    def _set_demo_motor_available(self, checked: bool) -> None:
        transport = self.motor_status_service.transport
        if isinstance(transport, DemoPiTransport) and self._pi_connected:
            transport.motor_online = checked
            self._poll_motor_status()

    def _set_demo_command_status(self, _index: int) -> None:
        transport = self.command_service.transport
        if isinstance(transport, DemoPiTransport):
            transport.command_status_code = self.demo_command_scenario.currentData()

    def _set_demo_telemetry_scenario(self, _index: int) -> None:
        transport = self.telemetry_service.transport
        if isinstance(transport, DemoPiTransport):
            transport.telemetry_scenario = self.demo_telemetry_scenario.currentData()

    def _set_demo_pi(self, enabled: bool) -> None:
        transport = DemoPiTransport() if enabled else None
        if enabled:
            self._real_pi_token = self.pi_link.token_edit.text()
            self.pi_link.token_edit.setText(DEMO_PI_TOKEN)
        elif self._real_pi_token is not None:
            self.pi_link.token_edit.setText(self._real_pi_token)
            self._real_pi_token = None
        for service in (
            self.connection_service, self.mission_service, self.command_service,
            self.telemetry_service, self.motor_status_service,
        ):
            service.transport = transport
        self._telemetry_seen_ids.clear()
        self._telemetry_unsupported = False
        self.pi_link.reset_result()
        if self._mission_busy:
            self.mission_status.clear()
        self._on_pi_link_state("warn", "NOT TESTED")
        self._on_motor_link_state(None)
        if not self._command_busy:
            self.command_status.setText(
                "Demo commands use the simulated HTTP scenario below." if enabled
                else "Connect PI LINK and MOTOR LINK to send commands."
            )
        self.demo_command_scenario.setCurrentIndex(0)
        self.demo_telemetry_scenario.setCurrentIndex(0)
        self.demo_links.setVisible(enabled)
        self.demo_pi_up.setChecked(enabled)

    def open_local_camera(self) -> None:
        if self.camera_phase != "offline":
            return
        self.retiring_workers = [worker for worker in self.retiring_workers if worker.is_alive()]
        if self.retiring_workers:
            self._set_status("Previous camera connection is still closing. Please wait.")
            return
        worker = LocalCameraWorker(
            self.local_device,
            capture_factory=self.local_capture_factory,
            frame_timeout_s=self.local_frame_timeout_s,
            reopen_interval_s=self.local_reopen_interval_s,
            max_frame_gap_s=self.local_max_frame_gap_s,
            lock_exposure_gain=self.local_lock_exposure_gain,
            exposure=self.local_exposure,
            gain=self.local_gain,
        )
        processor = PoseProcessor(worker, self.pose_estimator)
        processor.add_listener(self.pose_uplink.submit)   # luồng xử lý gửi thẳng, không qua GUI
        self.local_worker, self.local_processor = worker, processor
        self.camera_worker = worker
        self.camera_source = "LOCAL CAMERA"
        self.pose_stream = PoseStream()
        self.pose_rate = PoseRateTracker()
        self.pose_event_label.setText("LAST POSE EVENT  /  —")
        self.pose_log_label.setText("POSE LOG  /  waiting for LOCAL CAMERA")
        self.pose_label.setText("POSE  —  opening LOCAL CAMERA")
        self.camera_phase = "opening"
        self.camera_opened_at = time.monotonic()
        self._set_camera_state("LOCAL CAMERA OPENING", "#f5c518")
        self.marker_strip.show()
        self.demo_button.setEnabled(False)
        self.open_camera_button.setEnabled(False)
        self._set_status(f"Opening local camera {self.local_device}…")
        worker.start()
        processor.start()

    def _set_camera_state(self, text: str, color: str) -> None:
        self.camera_state.setText(text)
        self.camera_state.setStyleSheet(f"color: {color}; font-weight: 700;")

    def start_demo(self) -> None:
        if self.camera_phase != "offline":
            return
        self.demo_source = DemoCamera(self.marker_id, self.dictionary)
        self._real_calibration = self.calibration
        self.calibration = FloorCalibration.from_corners(
            [(0, 0), (959, 0), (959, 539), (0, 539)],
            self.floor_width.value(), self.floor_height.value(),
        )
        self.pose_estimator.calibration = self.calibration
        self.demo_mode = True
        self._set_demo_pi(True)
        self.camera_source = "DEMO"
        self.camera_worker = self.demo_source
        self.demo_session_id = str(uuid.uuid4())
        self.pose_uplink.open_session(self.demo_session_id)
        self.pose_rate = PoseRateTracker()
        self.pose_event_label.setText("LAST POSE EVENT  /  —")
        self.pose_log_label.setText("POSE LOG  /  waiting for demo")
        self.camera_phase = "opening"
        self.camera_opened_at = time.monotonic()
        self.camera_state.setText("DEMO STARTING")
        self.camera_state.setStyleSheet("color: #f5c518; font-weight: 700;")
        self.marker_strip.show()
        self.demo_button.setEnabled(False)
        self.open_camera_button.setEnabled(False)
        self.hide_marker_checkbox.setEnabled(True)
        self.jump_button.setEnabled(True)
        self._set_status("Starting synthetic camera demo. No USB camera is used.")
        self.demo_source.start()

    def _toggle_demo_marker(self, hidden: bool) -> None:
        if self.demo_source is not None:
            self.demo_source.hidden = hidden

    def _inject_demo_jump(self) -> None:
        if self.demo_source is not None:
            self.demo_source.inject_jump()
            self._set_status("Demo: the next marker frame will jump; watch for POSE REJECTED.")

    def close_camera(self) -> None:
        self.calibrating = False
        self.checking_calibration = False
        self.pending_check_world = None
        self.corner_clicks.clear()
        was_active = self.camera_phase != "offline"
        was_demo = self.demo_mode
        was_local = self.local_worker is not None
        processor = self.local_processor
        self.local_worker = self.local_processor = None
        if processor is not None:
            processor.stop()
            processor.join(0.5)    # estimator dùng chung với DEMO/hiệu chuẩn: đợi nó thôi dùng
        worker = self.camera_worker
        self.camera_worker = None
        if worker is not None:
            worker.stop()
            if isinstance(worker, LocalCameraWorker) and worker.is_alive():
                self.retiring_workers.append(worker)
        if self.demo_mode:
            self.calibration = self._real_calibration
            self.pose_estimator.calibration = self.calibration
            self._real_calibration = None
            self.demo_source = None
            self.demo_mode = False
            self._set_demo_pi(False)
        self.hide_marker_checkbox.blockSignals(True)
        self.hide_marker_checkbox.setChecked(False)
        self.hide_marker_checkbox.blockSignals(False)
        self.hide_marker_checkbox.setEnabled(False)
        self.jump_button.setEnabled(False)
        self.demo_button.setEnabled(True)
        self.open_camera_button.setEnabled(not self.retiring_workers)
        self.camera_phase = "offline"
        self.camera_source = None
        self.camera_view.clear_frame()
        self._clear_markers()
        self.camera_state.setText("CAMERA OFFLINE")
        self.camera_state.setStyleSheet("color: #e5484d; font-weight: 700;")
        self.pose_label.setText("POSE  —  camera closed")
        self.motor_pose.setText("Camera pose: waiting for marker")
        if was_active and (was_demo or was_local):
            now_ns = time.monotonic_ns()
            self._record_pose(
                PoseSample(
                    time.time_ns() // 1_000_000,
                    now_ns,
                    None,
                    PoseStatus.CAMERA_OFFLINE,
                    0.0,
                ),
                has_frame=False,
            )
        self.pose_uplink.close_session()    # gửi /v1/pose/end ở luồng nền, không chặn GUI
        self.demo_session_id = None
        self._refresh_pose_link()
        self._finish_pose_log()
        self.pose_rate = PoseRateTracker()
        self.pose_rate_label.setText("POSE STREAM  /  0.0 Hz  /  valid 0/0")
        self._set_status("Camera closed.")

    def _poll_camera(self) -> None:
        self.retiring_workers = [worker for worker in self.retiring_workers if worker.is_alive()]
        self._refresh_pose_link()
        if self.camera_phase == "offline":
            self.demo_button.setEnabled(True)
            self.open_camera_button.setEnabled(not self.retiring_workers)
            return
        worker = self.camera_worker
        if worker is None:
            return
        if self.camera_source == "LOCAL CAMERA":
            self._poll_local_camera()
            return
        for event, detail in worker.take_events():
            if event == "opened":
                self.camera_phase = "live"
                self.camera_last_frame_at = time.monotonic()
                self.pose_estimator.start_tracking(time.monotonic_ns())
                self._start_pose_log()
                self.camera_state.setText("DEMO LIVE")
                self.camera_state.setStyleSheet("color: #2ecc71; font-weight: 700;")
                self._set_status("Demo live. Hide marker or inject a jump to test pose states.")
            elif event == "error":
                self.close_camera()
                self._set_status(f"Camera error: {detail}")
                return
            elif event == "closed":
                self.close_camera()
                self._set_status("Camera disconnected.")
                return
        if self.camera_phase == "opening":
            if time.monotonic() - self.camera_opened_at > self.CAMERA_OPEN_TIMEOUT_S:
                self.close_camera()
                self._set_status("Camera did not respond within 5 seconds. Check the connection.")
            return
        frame = worker.take_frame()
        if frame is not None:
            self.camera_last_frame_at = time.monotonic()
            self._update_frame(frame)
        elif time.monotonic() - self.camera_last_frame_at > self.CAMERA_FRAME_TIMEOUT_S:
            self.close_camera()
            self._set_status("Camera stopped sending frames. Check the connection.")
        if self.camera_phase == "live" and self.demo_mode:
            lost = self.pose_estimator.poll_timeout(
                time.monotonic_ns(), time.time_ns() // 1_000_000
            )
            if lost is not None:
                self._record_pose(lost, has_frame=False)
                self.pose_event_label.setText("LAST POSE EVENT  /  POSE_LOST")
                self.pose_label.setText("POSE LOST  —  marker absent beyond timeout")
                self.motor_pose.setText("Camera pose: lost")
            self._refresh_pose_metrics()

    _LOCAL_STATE_STYLE = {
        CameraState.OPENING: ("LOCAL CAMERA OPENING", "#f5c518"),
        CameraState.LIVE: ("LOCAL CAMERA LIVE", "#2ecc71"),
        CameraState.LOST: ("LOCAL CAMERA LOST", "#e5484d"),
        CameraState.REOPENING: ("LOCAL CAMERA REOPENING", "#f5c518"),
    }

    def _poll_local_camera(self) -> None:
        worker, processor = self.local_worker, self.local_processor
        if worker is None or processor is None:
            return
        for event in worker.take_events():
            if event.kind == "session_opened":
                self.pose_uplink.open_session(event.session_id)
                continue
            if event.kind == "session_closed":
                self.pose_uplink.camera_lost(event.session_id)
                continue
            if event.state is CameraState.CLOSED:
                continue
            text, color = self._LOCAL_STATE_STYLE[event.state]
            self._set_camera_state(text, color)
            if event.state is CameraState.LIVE:
                self.camera_phase = "live"
                if self.pose_logger is None:
                    self._start_pose_log()
                self._set_status(f"Local camera live. {event.detail}")
            elif event.state in (CameraState.LOST, CameraState.REOPENING):
                self.camera_phase = "reconnecting"
                self.camera_view.clear_frame()
                self._show_markers((), self.pose_estimator.marker_id)
                if event.state is CameraState.LOST:
                    self.pose_label.setText(f"POSE  —  camera lost: {event.detail}")
                    self.motor_pose.setText("Camera pose: camera lost")
                    self._set_status(f"Local camera lost: {event.detail}. Reopening automatically.")
        for item in processor.drain_samples():
            self._record_pose(item.sample, has_frame=item.has_frame, send=False)
            self.pose_rate.add(item.sample)
            if item.sample.status is PoseStatus.POSE_LOST and not item.has_frame:
                self.pose_event_label.setText("LAST POSE EVENT  /  POSE_LOST")
        result = processor.take_result()
        if result is not None and worker.state is CameraState.LIVE:
            self._show_estimate(result.captured, result.estimate, record=False)
        self._refresh_pose_metrics()

    def _apply_calibration_to_estimator(self, calibration: FloorCalibration | None) -> None:
        """Đổi hiệu chuẩn của estimator; khi LOCAL CAMERA chạy thì đi qua luồng xử lý."""
        processor = self.local_processor
        if processor is not None:
            processor.configure(lambda estimator: setattr(estimator, "calibration", calibration))
            return
        self.pose_estimator.calibration = calibration
        self.pose_estimator.start_tracking(time.monotonic_ns())

    def _update_frame(self, captured: CapturedFrame) -> None:
        try:
            estimate = self.pose_estimator.estimate(captured)
        except (ValueError, cv2.error) as exc:
            self.close_camera()
            self._set_status(f"Camera processing error: {exc}")
            return
        self._show_estimate(captured, estimate, record=True)

    def _show_estimate(self, captured: CapturedFrame, estimate, *, record: bool) -> None:
        """Vẽ và hiển thị một kết quả ước lượng. `record=False` khi mẫu đã được ghi riêng
        (LOCAL CAMERA: PoseProcessor giữ mọi mẫu, kể cả khi GUI bỏ qua khung hình)."""
        sample = estimate.sample
        observation = estimate.observation
        if record:
            self._record_pose(sample, has_frame=True)
            self.pose_rate.add(sample)
        if not sample.valid:
            self.pose_event_label.setText(f"LAST POSE EVENT  /  {sample.status.value}")
        frame = captured.image
        self._draw_waypoints(frame)
        vehicle_id = self.pose_estimator.marker_id
        self._show_markers(estimate.markers, vehicle_id)
        for marker in estimate.markers:
            if marker.marker_id != vehicle_id:
                corners = marker.corners.astype("int32")
                cv2.polylines(frame, [corners], True, (0, 190, 255), 3)
                cv2.putText(frame, str(marker.marker_id), tuple(int(v) for v in corners[0]),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 190, 255), 2)
        if observation is None:
            if sample.status is PoseStatus.POSE_LOST:
                self.pose_label.setText("POSE LOST  —  marker absent beyond timeout")
                self.motor_pose.setText("Camera pose: lost")
            else:
                self.pose_label.setText("MARKER MISSING  —  waiting for timeout")
                self.motor_pose.setText("Camera pose: marker temporarily missing")
        else:
            cv2.polylines(frame, [observation.corners.astype("int32")], True, (0, 220, 70), 3)
            center = tuple(round(value) for value in observation.center_px)
            front = tuple(round(value) for value in observation.forward_px)
            cv2.arrowedLine(frame, center, front, (0, 220, 70), 3)
            if sample.status is PoseStatus.UNCALIBRATED:
                self.pose_label.setText(
                    f"MARKER {self.marker_id}  /  pixel ({center[0]}, {center[1]})  /  floor not calibrated"
                )
                self.motor_pose.setText("Camera pose: floor not calibrated")
            elif sample.valid and sample.pose is not None:
                pose = sample.pose
                heading_deg = math.degrees(pose.heading_rad)
                self.pose_label.setText(
                    f"ROBOT CENTRE  /  X {pose.x_m:.3f} m  /  Y {pose.y_m:.3f} m  /  "
                    f"HEADING {heading_deg:.1f}°  /  {pose.timestamp_ms} ms"
                )
                self.motor_pose.setText(
                    f"Camera pose: ({pose.x_m:.2f}, {pose.y_m:.2f}) m · heading {heading_deg:.1f}°"
                )
                if self.calibration is not None:
                    centre_x, centre_y = self.calibration.world_to_pixel(pose.x_m, pose.y_m)
                    if math.isfinite(centre_x) and math.isfinite(centre_y):
                        robot_centre = (round(centre_x), round(centre_y))
                        cv2.line(frame, center, robot_centre, (255, 80, 220), 2)
                        cv2.drawMarker(
                            frame, robot_centre, (255, 80, 220), cv2.MARKER_CROSS, 18, 2
                        )
            else:
                if sample.status is PoseStatus.OUTLIER_REJECTED:
                    self.pose_label.setText("POSE REJECTED  —  motion jump exceeds filter limits")
                    self.motor_pose.setText("Camera pose: rejected outlier")
                else:
                    self.pose_label.setText("POSE INVALID  —  check calibration geometry")
                    self.motor_pose.setText("Camera pose: invalid geometry")
        for index, point in enumerate(self.corner_clicks):
            pixel = tuple(round(value) for value in point)
            cv2.circle(frame, pixel, 7, (0, 200, 255), -1)
            cv2.putText(
                frame, str(index + 1), pixel, cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 200, 255), 2
            )
        self.camera_view.set_frame(frame)

    def _refresh_pose_metrics(self) -> None:
        metrics = self.pose_rate.metrics()
        latest = self.pose_stream.latest()
        quality = f"{latest.quality:.2f}" if latest is not None else "—"
        self.pose_rate_label.setText(
            f"POSE STREAM  /  {metrics.valid_hz:.1f} Hz  /  "
            f"valid {metrics.valid_count}/{metrics.total_count} "
            f"({metrics.valid_ratio * 100:.1f}%)  /  quality {quality}"
        )

    def _start_pose_log(self) -> None:
        try:
            self.pose_logger = PoseCsvLogger.start(self.pose_log_dir, demo=self.demo_mode)
        except OSError as exc:
            self.pose_log_label.setText(f"POSE LOG  /  error: {exc}")
        else:
            self.pose_log_label.setText(f"POSE LOG  /  {self.pose_logger.path}")

    def _record_pose(self, sample: PoseSample, *, has_frame: bool, send: bool = True) -> None:
        """`send=False` khi mẫu đã được luồng xử lý gửi thẳng (LOCAL CAMERA)."""
        self.pose_stream.publish(sample)
        if send and self.demo_session_id is not None:
            self.pose_uplink.submit(self.demo_session_id, sample)
        if self.pose_logger is None:
            return
        try:
            self.pose_logger.write(sample, has_frame=has_frame)
        except OSError as exc:
            self.pose_logger.close()
            self.pose_logger = None
            self.pose_log_label.setText(f"POSE LOG  /  write error: {exc}")

    def _finish_pose_log(self) -> None:
        logger = self.pose_logger
        self.pose_logger = None
        if logger is None:
            return
        try:
            logger.close()
            summary = summarize_pose_csv(logger.path)
        except (OSError, ValueError) as exc:
            self.pose_log_label.setText(f"POSE LOG  /  summary error: {exc}")
            return
        self.pose_log_label.setText(
            f"RUN LOG  /  {logger.path}\n"
            f"RUN SUMMARY  /  {summary.valid_hz:.2f} valid Hz  /  "
            f"{summary.valid_count}/{summary.frame_count} valid "
            f"({summary.valid_ratio * 100:.1f}%)  /  "
            f"{summary.frame_hz:.2f} frame Hz  /  {summary.duration_s:.1f} s"
        )

    def _draw_waypoints(self, frame) -> None:
        if self.calibration is None:
            return
        pixels = [
            self.calibration.world_to_pixel(point.x_m, point.y_m)
            for point in self.waypoints
        ]
        for index, (x, y) in enumerate(pixels):
            pixel = (round(x), round(y))
            cv2.circle(frame, pixel, 5, (255, 170, 0), -1)
            cv2.putText(
                frame, str(index), (pixel[0] + 7, pixel[1] - 7),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 170, 0), 2,
            )
            if index:
                previous = tuple(round(value) for value in pixels[index - 1])
                cv2.line(frame, previous, pixel, (255, 170, 0), 2)
        for index, check in enumerate(() if self.demo_mode else self.check_points, start=1):
            pixel = (round(check.pixel_x), round(check.pixel_y))
            cv2.drawMarker(frame, pixel, (200, 80, 230), cv2.MARKER_CROSS, 14, 2)
            cv2.putText(
                frame, f"C{index}", (pixel[0] + 7, pixel[1] + 7),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 80, 230), 2,
            )

    def begin_calibration(self) -> None:
        if self.demo_mode:
            self._set_status("Demo calibration is temporary; use a real camera to save calibration.")
            return
        if self.camera_phase != "live":
            QtWidgets.QMessageBox.information(self, "Calibration", "Open the camera first.")
            return
        self.calibrating = True
        self.checking_calibration = False
        self.pending_check_world = None
        self.corner_clicks.clear()
        self._set_status("Calibration: click corner 1 of 4 (top-left).")

    def begin_calibration_check(self) -> None:
        if self.demo_mode:
            self._set_status("Use a real camera for floor accuracy checks.")
            return
        if self.camera_phase != "live" or self.calibration is None:
            self._set_status("Open the camera and calibrate the floor before checking error.")
            return
        self.calibrating = False
        self.corner_clicks.clear()
        self.checking_calibration = True
        self.pending_check_world = (
            self.check_world_x.value(), self.check_world_y.value()
        )
        self._set_status(
            f"Click measured floor point ({self.pending_check_world[0]:.3f}, "
            f"{self.pending_check_world[1]:.3f}) m on the image."
        )

    def clear_calibration_checks(self) -> None:
        self.checking_calibration = False
        self.pending_check_world = None
        self.check_points.clear()
        self.check_report_label.setText("0 check points · use ≥9 across the floor")
        self._set_status("Calibration check points cleared.")

    def export_calibration_checks(self) -> None:
        if self.calibration is None or not self.check_points:
            self._set_status("Record at least one measured check point before export.")
            return
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Export homography errors",
            str(self.config_dir / "calibration_check.csv"),
            "CSV files (*.csv)",
        )
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != ".csv":
            path = path.with_suffix(".csv")
        try:
            save_calibration_report(
                path, evaluate_calibration(self.calibration, self.check_points)
            )
        except (OSError, ValueError) as exc:
            QtWidgets.QMessageBox.critical(self, "Calibration check", str(exc))
            return
        self._set_status(f"Calibration errors saved to {path}")

    def _refresh_calibration_report(self) -> None:
        if self.calibration is None or not self.check_points:
            self.check_report_label.setText("0 check points · use ≥9 across the floor")
            return
        report = evaluate_calibration(self.calibration, self.check_points)
        self.check_report_label.setText(
            f"{report.count} points · mean {report.mean_error_m * 100:.1f} cm · "
            f"RMSE {report.rmse_m * 100:.1f} cm · max {report.max_error_m * 100:.1f} cm"
        )

    def _on_preview_click(self, x: float, y: float) -> None:
        if self.camera_phase != "live":
            return
        if self.calibrating:
            self.corner_clicks.append((x, y))
            if len(self.corner_clicks) < 4:
                self._set_status(f"Calibration: click corner {len(self.corner_clicks) + 1} of 4.")
                return
            try:
                calibration = FloorCalibration.from_corners(
                    self.corner_clicks, self.floor_width.value(), self.floor_height.value()
                )
                calibration.save(self.calibration_path)
            except (ValueError, OSError, cv2.error) as exc:
                QtWidgets.QMessageBox.critical(self, "Calibration", str(exc))
            else:
                self.calibration = calibration
                self._apply_calibration_to_estimator(calibration)
                self.check_points.clear()
                self._refresh_calibration_report()
                self._set_status(f"Calibration saved to {self.calibration_path}")
            finally:
                self.calibrating = False
                self.corner_clicks.clear()
            return
        if self.checking_calibration:
            self.checking_calibration = False
            world = self.pending_check_world
            self.pending_check_world = None
            if world is None:
                return
            point = CalibrationCheckPoint(x, y, *world)
            self.check_points.append(point)
            try:
                report = evaluate_calibration(self.calibration, self.check_points)
            except ValueError as exc:
                self.check_points.pop()
                self._set_status(f"Cannot evaluate check point: {exc}")
                return
            self._refresh_calibration_report()
            self._set_status(
                f"Check point {report.count}: error {report.residuals[-1].error_m * 100:.1f} cm. "
                "Measure more independent points across the floor."
            )
            return
        if self.calibration is None:
            self._set_status("Calibrate the floor before adding waypoints on the image.")
            return
        world_x, world_y = self.calibration.pixel_to_world(x, y)
        self.waypoints.append(
            Waypoint(len(self.waypoints), world_x, world_y, self.target_speed.value())
        )
        self._refresh_path()
        self._set_status(f"Added waypoint {len(self.waypoints) - 1}.")

    def _refresh_path(self) -> None:
        self.path_list.clear()
        for point in self.waypoints:
            self.path_list.addItem(
                f"{point.index}: ({point.x_m:.2f}, {point.y_m:.2f}) m  "
                f"{point.target_speed_mps:.2f} m/s"
            )

    def load_path(self) -> None:
        filename, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Load waypoints", str(self.config_dir / "paths"), "CSV files (*.csv)"
        )
        if not filename:
            return
        try:
            waypoints = load_waypoints(Path(filename))
            errors = validate_waypoints(waypoints)
            if errors:
                raise ValueError("; ".join(errors))
        except (OSError, KeyError, ValueError) as exc:
            QtWidgets.QMessageBox.critical(self, "Waypoints", str(exc))
            return
        self.waypoints = waypoints
        self._refresh_path()
        self._set_status(f"Loaded {len(waypoints)} waypoints from {filename}")

    def save_path(self) -> None:
        errors = validate_waypoints(self.waypoints)
        if errors:
            QtWidgets.QMessageBox.critical(self, "Waypoints", "; ".join(errors))
            return
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save waypoints", str(self.config_dir / "paths"), "CSV files (*.csv)"
        )
        if filename:
            path = Path(filename)
            if path.suffix.lower() != ".csv":
                path = path.with_suffix(".csv")
            try:
                save_waypoints(path, self.waypoints)
            except OSError as exc:
                QtWidgets.QMessageBox.critical(self, "Waypoints", str(exc))
            else:
                self._set_status(f"Saved {len(self.waypoints)} waypoints to {path}")

    def _write_credentials(self, status: QtWidgets.QLabel) -> tuple[str, str] | None:
        host, token = self.pi_link.credentials()
        if not token.strip():
            status.setText("Nhập token Raspberry Pi")
            return None
        if not self.demo_mode and not host:
            status.setText("Enter the Raspberry Pi IP address in PI LINK.")
            return None
        return host, token

    def send_mission(self) -> None:
        if not self._pi_connected or self._mission_busy:
            return
        credentials = self._write_credentials(self.mission_status)
        if credentials is None:
            return
        waypoints = self.waypoints.copy()
        errors = validate_waypoints(waypoints)
        if errors:
            self.mission_status.setText(" ".join(errors))
            return
        host, token = credentials
        if self.mission_service.submit(
            "mission", host, token, lambda client: client.send_mission(waypoints)
        ):
            self.mission_status.setText("Sending mission…")

    def _set_mission_busy(self, busy: bool) -> None:
        self._mission_busy = busy
        self._update_mission_button()

    def _update_mission_button(self) -> None:
        self.send_mission_button.setEnabled(self._pi_connected and not self._mission_busy)

    def _on_mission_finished(
        self, operation: str, _host: str, reply: PiReply | None, error: PiError | None
    ) -> None:
        if operation != "mission":
            return
        if error is not None:
            if error.kind in _WRITE_AUTH_ERRORS:
                self.mission_status.setText(_WRITE_AUTH_ERRORS[error.kind])
                return
            reason = {
                "timeout": "Connection timed out",
                "unreachable": "Cannot reach Raspberry Pi",
                "bad_request": "Pi rejected the mission",
                "bad_response": "Invalid reply from Pi",
                "server_error": "Pi server error",
                "bad_config": "Invalid connection settings",
            }.get(error.kind, "Unexpected error")
            detail = f" ({error.detail})" if error.detail else ""
            self.mission_status.setText(f"Mission failed: {reason}{detail}")
        else:
            assert reply is not None
            self.mission_status.setText("Mission accepted")

    def delete_waypoint(self) -> None:
        index = self.path_list.currentRow()
        if index < 0:
            return
        del self.waypoints[index]
        self.waypoints = [
            Waypoint(position, point.x_m, point.y_m, point.target_speed_mps)
            for position, point in enumerate(self.waypoints)
        ]
        self._refresh_path()

    def clear_waypoints(self) -> None:
        self.waypoints.clear()
        self._refresh_path()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:  # noqa: N802
        self._closing = True
        self.pi_link.shutdown()
        self._stop_motor_status()
        self.mission_report_timer.stop()
        self.mission_history_timer.stop()
        self.telemetry_timer.stop()
        self._reset_motor_telemetry()
        self.frame_timer.stop()
        self.close_camera()
        self.pose_uplink.shutdown()
        self.connection_service.shutdown()
        self.mission_service.shutdown()
        self.command_service.shutdown()
        self.telemetry_service.shutdown()
        self.motor_status_service.shutdown()
        self.mission_report_service.shutdown()
        super().closeEvent(event)


def run_gui(config_dir: Path, *, demo: bool = False) -> None:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    window = RobotApp(config_dir)
    window.show()
    if demo:
        window.start_demo()
    app.exec()
