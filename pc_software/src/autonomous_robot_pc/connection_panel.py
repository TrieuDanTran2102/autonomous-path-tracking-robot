"""Connection inputs and results for the dashboard PI LINK section."""

from __future__ import annotations

import logging
import os
import re
import time
from datetime import datetime
from functools import partial

from PySide6 import QtCore, QtWidgets

from autonomous_robot_pc.communication.connection_service import ConnectionService
from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient, PiReply

TOKEN_ENV = "PI_API_TOKEN"
PING_CONNECTED_MS = 1000
PING_RETRY_MS = 3000
PING_FAILURE_LIMIT = 3
PING_TIMEOUT = (0.35, 0.65)  # Separate connect/read limits in seconds.
LOG = logging.getLogger(__name__)

_ERROR_TEXT = {
    "bad_config": "Cấu hình chưa hợp lệ",
    "unreachable": "Không kết nối được tới Pi",
    "timeout": "Hết thời gian chờ Pi",
    "unauthorized": "Pi từ chối token",
    "forbidden": "Pi từ chối yêu cầu",
    "bad_request": "Pi từ chối dữ liệu gửi lên",
    "server_error": "Lỗi phía Pi",
    "bad_response": "Phản hồi của Pi không hợp lệ",
    "unexpected": "Lỗi không xác định",
}
# Mức hiển thị trên header: tới được Pi nhưng dùng chưa được -> "warn", còn lại "down".
_WARN_KINDS = frozenset({"unauthorized", "forbidden", "bad_request", "server_error", "bad_response"})


class ConnectionPanel(QtWidgets.QGroupBox):
    # level: "ok" | "warn" | "down"; text: nhãn ngắn cho header
    link_state_changed = QtCore.Signal(str, str)
    status_message = QtCore.Signal(str)
    manual_ping_succeeded = QtCore.Signal()

    def __init__(
        self,
        service: ConnectionService,
        parent: QtWidgets.QWidget | None = None,
        *,
        settings: QtCore.QSettings | None = None,
    ) -> None:
        super().__init__("PI LINK", parent)
        self._settings = settings or QtCore.QSettings("autonomous_robot", "pc_dashboard")
        self._service = service
        service.busy_changed.connect(self._set_busy)
        service.finished.connect(self._on_finished)

        self.host_edit = QtWidgets.QLineEdit(str(self._settings.value("pi/host", "")))
        self.host_edit.setPlaceholderText("IP của Pi, ví dụ 192.168.1.15")
        self.token_edit = QtWidgets.QLineEdit(os.environ.get(TOKEN_ENV, ""))
        self.token_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText(f"Token (hoặc biến môi trường {TOKEN_ENV})")
        self._session = 0
        self._applied: tuple[str, str] | None = None
        self._pending_manual = False
        self._manual_waiting = False
        self._busy = False
        self._monitored = False
        self._online = False
        self._failures = 0
        self._started_at = 0.0
        self._closing = False
        self.ping_timer = QtCore.QTimer(self)
        self.ping_timer.timeout.connect(self._poll_ping)
        self.host_edit.textChanged.connect(self._credentials_changed)
        self.token_edit.textChanged.connect(self._credentials_changed)
        self.test_button = QtWidgets.QPushButton("Test connection")
        self.test_button.setProperty("role", "primary")
        self.test_button.clicked.connect(self.test_connection)
        self.result_label = QtWidgets.QLabel("Chưa kiểm tra")
        self.result_label.setObjectName("muted")
        self.result_label.setWordWrap(True)
        self.result_label.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
        )

        layout = QtWidgets.QVBoxLayout(self)
        credentials_row = QtWidgets.QHBoxLayout()
        credentials_row.addWidget(self.host_edit, 1)
        credentials_row.addWidget(self.token_edit, 1)
        layout.addLayout(credentials_row)
        layout.addWidget(self.test_button)
        layout.addWidget(self.result_label)

    # ---- hành động từ UI ----
    def test_connection(self) -> None:
        if self._closing:
            return
        credentials = self.credentials()
        host, _ = credentials
        if not host and self._service.transport is None:
            self._show("Enter the Raspberry Pi IP address.")
            return
        if credentials != self._applied:
            self._reset_session()
        self._session += 1
        self._applied = credentials
        self._pending_manual = self._manual_waiting = True
        self.ping_timer.stop()
        LOG.info("PI LINK session %d started (manual ping)", self._session)
        self._show("Connecting...")
        self._update_test_button()
        self._start_pending_manual()

    def credentials(self) -> tuple[str, str]:
        return self.host_edit.text().strip(), self.token_edit.text()

    def reset_result(self) -> None:
        self._reset_session()
        self._show("Run Test connection.")

    def _credentials_changed(self) -> None:
        self._reset_session()
        if self._service.transport is None:
            self._show("Connection settings changed. Test connection again.")

    def _reset_session(self) -> None:
        self._session += 1
        self._applied = None
        self._pending_manual = self._manual_waiting = False
        self._monitored = self._online = False
        self._failures = 0
        self.ping_timer.stop()
        self._update_test_button()

    def shutdown(self) -> None:
        self._closing = True
        self._reset_session()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        if not busy:
            self._start_pending_manual()

    def _update_test_button(self) -> None:
        self.test_button.setEnabled(not self._closing and not self._manual_waiting)

    def _start_pending_manual(self) -> None:
        if self._pending_manual and not self._busy:
            self._pending_manual = False
            self._start_ping("manual")

    def _poll_ping(self) -> None:
        if self._monitored and not self._busy and not self._manual_waiting:
            self._start_ping("periodic")

    def _start_ping(self, mode: str) -> None:
        assert self._applied is not None
        self._started_at = time.monotonic()
        self._service.submit(
            f"{self._session}:{mode}", *self._applied, partial(PiHttpClient.ping, timeout=PING_TIMEOUT)
        )

    def _schedule_ping(self) -> None:
        if self._monitored:
            interval = PING_CONNECTED_MS if self._online else PING_RETRY_MS
            if not self.ping_timer.isActive() or self.ping_timer.interval() != interval:
                self.ping_timer.start(interval)

    def _show(self, message: str) -> None:
        self.result_label.setText(message)

    def _save_address(self, host: str) -> None:
        self._settings.setValue("pi/host", host)
        self._settings.sync()  # ghi ngay, phòng khi ứng dụng bị tắt đột ngột

    def _on_finished(self, op: str, host: str, reply: PiReply | None, error: PiError | None) -> None:
        session, _, mode = op.partition(":")
        if self._closing or session != str(self._session):
            return
        manual = mode == "manual"
        if manual:
            self._manual_waiting = False
            self._update_test_button()
        stamp = datetime.now().strftime("%H:%M:%S")
        if error is not None:
            self._failures += 1
            elapsed = (time.monotonic() - self._started_at) * 1000
            if self._failures == 1:
                LOG.warning("PI LINK ping failed: reason=%s failures=1 elapsed_ms=%.0f",
                            error.kind, elapsed)
            if not manual and (not self._online or self._failures < PING_FAILURE_LIMIT):
                return
            if self._online:
                LOG.warning("PI LINK down: reason=%s failures=%d elapsed_ms=%.0f",
                            error.kind, self._failures, elapsed)
            self._online = False
            label = _ERROR_TEXT.get(error.kind, _ERROR_TEXT["unexpected"])
            detail = f" ({error.detail})" if re.fullmatch(r"HTTP [1-5][0-9]{2}", error.detail) else ""
            message = f"[{stamp}] {label}{detail}"
            if not manual:
                self.link_state_changed.emit("down", "DOWN")
            elif error.kind == "unauthorized":
                self.link_state_changed.emit("warn", "AUTH FAILED")
            elif error.kind in _WARN_KINDS:
                self.link_state_changed.emit("warn", "ERROR")
            else:
                self.link_state_changed.emit("down", "DOWN")
        else:
            assert reply is not None
            recovered = self._monitored and not self._online
            if recovered:
                LOG.info("PI LINK recovered: reason=ping_ok failures=%d latency_ms=%.0f",
                         self._failures, reply.latency_ms)
            self._failures = 0
            self._monitored = self._online = True
            self._schedule_ping()
            if not manual and not recovered:
                LOG.debug("PI LINK ping succeeded: latency_ms=%.0f", reply.latency_ms)
                return
            message = f"[{stamp}] Pi responded to ping ({reply.latency_ms:.0f} ms)."
            if manual and self._service.transport is None:
                self._save_address(host)
            self.link_state_changed.emit("ok", "CONNECTED")
            if manual:
                self.manual_ping_succeeded.emit()
        self._schedule_ping()
        self._show(message)
        self.status_message.emit(message)
