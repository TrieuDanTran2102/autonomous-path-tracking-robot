"""Connection inputs and results for the dashboard PI LINK section."""

from __future__ import annotations

import os
from datetime import datetime

from PySide6 import QtCore, QtWidgets

from autonomous_robot_pc.communication.connection_service import ConnectionService
from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient, PiReply

TOKEN_ENV = "PI_API_TOKEN"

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
        self._credentials_revision = 0
        self._ping_revision = 0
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
        host, token = self.credentials()
        if not host and self._service.transport is None:
            self._show("Enter the Raspberry Pi IP address.")
            return
        if self._service.submit("ping", host, token, PiHttpClient.ping):
            self._ping_revision = self._credentials_revision
            self._show("Connecting...")

    def credentials(self) -> tuple[str, str]:
        return self.host_edit.text().strip(), self.token_edit.text()

    def reset_result(self) -> None:
        self._show("Run Test connection.")

    def _credentials_changed(self) -> None:
        self._credentials_revision += 1
        if self._service.transport is None:
            self._show("Connection settings changed. Test connection again.")

    def _set_busy(self, busy: bool) -> None:
        self.test_button.setEnabled(not busy)

    def _show(self, message: str) -> None:
        self.result_label.setText(message)

    def _save_address(self, host: str) -> None:
        self._settings.setValue("pi/host", host)
        self._settings.sync()  # ghi ngay, phòng khi ứng dụng bị tắt đột ngột

    def _on_finished(self, op: str, host: str, reply: PiReply | None, error: PiError | None) -> None:
        if op != "ping":
            return
        if self._service.transport is None and self._ping_revision != self._credentials_revision:
            return
        stamp = datetime.now().strftime("%H:%M:%S")
        if error is not None:
            label = _ERROR_TEXT.get(error.kind, _ERROR_TEXT["unexpected"])
            detail = f" ({error.detail})" if error.detail else ""
            message = f"[{stamp}] {label}{detail}"
            if error.kind == "unauthorized":
                self.link_state_changed.emit("warn", "AUTH FAILED")
            elif error.kind in _WARN_KINDS:
                self.link_state_changed.emit("warn", "ERROR")
            else:
                self.link_state_changed.emit("down", "DOWN")
        else:
            assert reply is not None
            message = f"[{stamp}] Pi responded to ping ({reply.latency_ms:.0f} ms)."
            if self._service.transport is None:
                self._save_address(host)
            self.link_state_changed.emit("ok", "CONNECTED")
        self._show(message)
        self.status_message.emit(message)
