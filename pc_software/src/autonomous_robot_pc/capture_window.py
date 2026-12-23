"""Small desktop tool for collecting traceable Pi camera images."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import cv2
import numpy as np
from PySide6 import QtCore, QtWidgets

from autonomous_robot_pc.camera.camera_view import CameraView
from autonomous_robot_pc.camera.pi_camera import PiCameraWorker
from autonomous_robot_pc.communication.connection_service import ConnectionService
from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient
from autonomous_robot_pc.connection_panel import ConnectionPanel


@dataclass(frozen=True)
class DecodedCapture:
    image: np.ndarray


def _read_saved_frame(client: PiHttpClient, session_id: str, capture_id: str) -> DecodedCapture:
    """Run PNG download and decompression in ConnectionService's worker thread."""
    saved = client.read_captured_image(session_id, capture_id)
    image = cv2.imdecode(np.frombuffer(saved.png, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise PiError("bad_response", "Pi returned an invalid saved PNG")
    return DecodedCapture(image)


class CaptureWindow(QtWidgets.QMainWindow):
    """The PC asks Pi to save; the PC never treats preview JPEG as an archive image."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ArUco | Thu ảnh hiệu chuẩn")
        self.resize(1150, 720)
        self.connection_service = ConnectionService(self)
        self.status_service = ConnectionService(self)
        self.capture_service = ConnectionService(self)
        self.status_service.finished.connect(self._on_status)
        self.capture_service.finished.connect(self._on_capture_finished)
        self.pi_connected = False
        self.camera_ready = False
        self.camera_worker: PiCameraWorker | None = None
        self.camera_signature: tuple | None = None
        self.session_id = str(uuid.uuid4())
        self.epoch = 0
        self.countdown_remaining: int | None = None
        self.capture_busy = False
        self.saved_record: dict | None = None

        root = QtWidgets.QWidget()
        self.setCentralWidget(root)
        layout = QtWidgets.QVBoxLayout(root)
        self.pi_link = ConnectionPanel(self.connection_service, self)
        self.pi_link.link_state_changed.connect(self._on_pi_link)
        self.pi_link.host_edit.textChanged.connect(self._disconnect)
        self.pi_link.token_edit.textChanged.connect(self._disconnect)
        layout.addWidget(self.pi_link)

        status_row = QtWidgets.QHBoxLayout()
        self.pi_state = QtWidgets.QLabel("PI LINK: CHƯA KẾT NỐI")
        self.camera_state = QtWidgets.QLabel("CAMERA LINK: CHƯA CÓ FRAME")
        status_row.addWidget(self.pi_state)
        status_row.addWidget(self.camera_state)
        status_row.addStretch(1)
        layout.addLayout(status_row)

        images = QtWidgets.QHBoxLayout()
        preview_column = QtWidgets.QVBoxLayout()
        preview_column.addWidget(QtWidgets.QLabel("PREVIEW TRỰC TIẾP"))
        self.preview_view = CameraView()
        preview_column.addWidget(self.preview_view, 1)
        images.addLayout(preview_column, 1)
        saved_column = QtWidgets.QVBoxLayout()
        self.saved_label = QtWidgets.QLabel("ẢNH ĐÃ LƯU: CHƯA CÓ")
        saved_column.addWidget(self.saved_label)
        self.saved_view = CameraView()
        self.saved_view.setText("Chưa có ảnh đã lưu trên Pi")
        saved_column.addWidget(self.saved_view, 1)
        images.addLayout(saved_column, 1)
        layout.addLayout(images, 1)

        controls = QtWidgets.QHBoxLayout()
        controls.addWidget(QtWidgets.QLabel("Bộ ảnh:"))
        self.mode_select = QtWidgets.QComboBox()
        self.mode_select.addItem("Hiệu chuẩn", "calibration")
        self.mode_select.addItem("Kiểm tra hiệu chuẩn", "validation")
        self.mode_select.addItem("Thử pose ArUco", "pose_test")
        controls.addWidget(self.mode_select)
        self.capture_button = QtWidgets.QPushButton("Chụp sau 3 giây")
        self.capture_button.clicked.connect(self._capture_clicked)
        self.capture_button.setEnabled(False)
        controls.addWidget(self.capture_button)
        controls.addStretch(1)
        layout.addLayout(controls)
        self.message = QtWidgets.QLabel("Kết nối Pi rồi đưa mẫu vào khung preview.")
        layout.addWidget(self.message)

        self.frame_timer = QtCore.QTimer(self)
        self.frame_timer.setInterval(100)
        self.frame_timer.timeout.connect(self._poll_frames)
        self.frame_timer.start()
        self.status_timer = QtCore.QTimer(self)
        self.status_timer.setInterval(500)
        self.status_timer.timeout.connect(self._poll_status)
        self.countdown_timer = QtCore.QTimer(self)
        self.countdown_timer.setInterval(1000)
        self.countdown_timer.timeout.connect(self._countdown_tick)

    def _disconnect(self, *_args) -> None:
        self.epoch += 1
        self.pi_connected = False
        self.camera_ready = False
        self.camera_signature = None
        self.status_timer.stop()
        if self.camera_worker is not None:
            self.camera_worker.stop()
            self.camera_worker = None
        self.preview_view.clear_frame()
        self._cancel_countdown()
        self.pi_state.setText("PI LINK: CHƯA KẾT NỐI")
        self.camera_state.setText("CAMERA LINK: CHƯA CÓ FRAME")
        self._mark_saved_historical()
        self._update_button()

    def _on_pi_link(self, level: str, _text: str) -> None:
        if level != "ok":
            self._disconnect()
            self.pi_state.setText("PI LINK: MẤT KẾT NỐI")
            return
        self.pi_connected = True
        self.pi_state.setText("PI LINK: CONNECTED")
        host, token = self.pi_link.credentials()
        if self.camera_worker is not None:
            self.camera_worker.stop()
        self.camera_worker = PiCameraWorker(host, token)
        self.camera_worker.start()
        self.status_timer.start()
        self._poll_status()

    def _poll_status(self) -> None:
        if not self.pi_connected:
            return
        host, token = self.pi_link.credentials()
        self.status_service.submit(str(self.epoch), host, token,
                                   lambda client: client.read_status())

    def _on_status(self, operation: str, _host: str, reply: object | None,
                   error: PiError | None) -> None:
        if operation != str(self.epoch) or not self.pi_connected:
            return
        camera = reply.data.get("camera_link") if reply is not None and error is None else None
        if error is not None:
            reason = "TOKEN ERROR" if error.kind in ("unauthorized", "forbidden") else "STATUS ERROR"
            self.pi_state.setText(f"PI LINK: PING OK / {reason}")
        elif camera is not None:
            self.pi_state.setText("PI LINK: CONNECTED")
        if not isinstance(camera, dict):
            self._set_camera_ready(False, "CAMERA LINK: LỖI TRẠNG THÁI")
            return
        session = camera.get("camera_session_id")
        width = camera.get("frame_width_px")
        height = camera.get("frame_height_px")
        mode = camera.get("camera_mode")
        age = camera.get("frame_age_ms")
        ready = (camera.get("online") is True and self.camera_worker is not None
                 and isinstance(session, str) and session
                 and type(width) is int and width > 0 and type(height) is int and height > 0
                 and type(age) is int and age + reply.latency_ms < 1500
                 and isinstance(mode, dict))
        if ready:
            signature = (session, width, height, tuple(sorted(mode.items())))
            if self.camera_signature is not None and signature != self.camera_signature:
                self.session_id = str(uuid.uuid4())
                self.epoch += 1
                self._cancel_countdown()
                self._mark_saved_historical()
                self.message.setText("Camera hoặc chế độ ảnh đã đổi: bắt đầu phiên chụp mới.")
            self.camera_signature = signature
            self._set_camera_ready(True, f"CAMERA LINK: LIVE {width}×{height}")
        else:
            self._set_camera_ready(False, "CAMERA LINK: CHƯA CÓ FRAME TƯƠI")

    def _set_camera_ready(self, ready: bool, text: str) -> None:
        self.camera_ready = ready
        self.camera_state.setText(text)
        if not ready:
            self._cancel_countdown()
            self._mark_saved_historical()
        self._update_button()

    def _poll_frames(self) -> None:
        worker = self.camera_worker
        if worker is None:
            return
        for event, detail in worker.take_events():
            if event == "error":
                self.message.setText(f"Preview: {detail}")
            elif event == "closed" and self.camera_worker is worker:
                self.camera_worker = None
                self.preview_view.clear_frame()
                self._set_camera_ready(False, "CAMERA LINK: PREVIEW NGẮT")
        frame = worker.take_frame()
        if frame is not None and self.camera_worker is worker:
            self.preview_view.set_frame(frame.image)

    def _capture_clicked(self) -> None:
        if self.countdown_remaining is not None:
            self._cancel_countdown()
            self.message.setText("Đã hủy lượt chụp.")
            return
        if not self.pi_connected or not self.camera_ready or self.capture_busy:
            return
        self.countdown_remaining = 3
        self.capture_button.setText("Hủy (3)")
        self.countdown_timer.start()

    def _cancel_countdown(self) -> None:
        self.countdown_timer.stop()
        self.countdown_remaining = None
        self._update_button()

    def _countdown_tick(self) -> None:
        if not self.pi_connected or not self.camera_ready:
            self._cancel_countdown()
            return
        assert self.countdown_remaining is not None
        self.countdown_remaining -= 1
        if self.countdown_remaining > 0:
            self.capture_button.setText(f"Hủy ({self.countdown_remaining})")
            return
        self._cancel_countdown()
        self._start_capture()

    def _start_capture(self) -> None:
        if self.camera_signature is None:
            return
        session, width, height, _mode = self.camera_signature
        payload = {"session_id": self.session_id, "capture_id": str(uuid.uuid4()),
                   "mode": self.mode_select.currentData(),
                   "expected_camera_session_id": session,
                   "expected_frame_width_px": width, "expected_frame_height_px": height}
        host, token = self.pi_link.credentials()
        self.capture_busy = self.capture_service.submit(
            f"save:{self.epoch}", host, token,
            lambda client: client.capture_image(payload),
        )
        if self.capture_busy:
            self.message.setText("Pi đang lưu PNG và metadata…")
        self._update_button()

    def _on_capture_finished(self, operation: str, _host: str, reply: object | None,
                             error: PiError | None) -> None:
        stage, _, epoch = operation.partition(":")
        self.capture_busy = False
        if epoch != str(self.epoch):
            self._update_button()
            return
        if error is not None or reply is None:
            label = "Chụp thất bại" if stage == "save" else "Đã lưu nhưng chưa đọc lại được PNG"
            self.message.setText(f"{label}: {error}")
            self._mark_saved_historical()
            self._update_button()
            return
        if stage == "save":
            record = reply.data
            host, token = self.pi_link.credentials()
            started = self.capture_service.submit(
                f"image:{self.epoch}", host, token,
                lambda client: _read_saved_frame(client, record["session_id"],
                                                 record["capture_id"]),
            )
            self.capture_busy = started
            self.message.setText("Đã lưu; đang đọc lại đúng PNG từ Pi…" if started
                                 else "Đã lưu nhưng chưa đọc lại được PNG.")
            self._pending_record = record if started else None
        elif stage == "image" and isinstance(reply, DecodedCapture):
            self.saved_view.set_frame(reply.image)
            self.saved_record = self._pending_record
            self.saved_label.setText(
                f"ẢNH ĐÃ LƯU: {self.saved_record['mode']} / "
                f"frame {self.saved_record['frame_id']} / "
                f"{self.saved_record['capture_id']}"
            )
            self.message.setText("Đã xác nhận PNG lưu trên Pi.")
        self._update_button()

    def _mark_saved_historical(self) -> None:
        if self.saved_record is not None and "LỊCH SỬ" not in self.saved_label.text():
            self.saved_label.setText(self.saved_label.text() + "  [ẢNH LỊCH SỬ]")

    def _update_button(self) -> None:
        self.capture_button.setEnabled(
            self.countdown_remaining is not None
            or self.pi_connected and self.camera_ready and not self.capture_busy
        )
        if self.countdown_remaining is None:
            self.capture_button.setText("Chụp sau 3 giây")

    def closeEvent(self, event) -> None:  # noqa: N802
        self._disconnect()
        self.frame_timer.stop()
        self.pi_link.shutdown()
        self.connection_service.shutdown()
        self.status_service.shutdown()
        self.capture_service.shutdown()
        super().closeEvent(event)
