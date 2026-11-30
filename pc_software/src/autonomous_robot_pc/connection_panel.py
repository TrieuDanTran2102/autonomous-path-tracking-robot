"""Connection inputs and results for the dashboard PI LINK section."""

from __future__ import annotations

import os
from datetime import datetime

from PySide6 import QtCore, QtWidgets

from autonomous_robot_pc.communication.connection_service import ConnectionService
from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient, PiReply

TOKEN_ENV = "PI_API_TOKEN"
MAX_TEXT_CHARS = 500  # server Pi giới hạn body 4096 byte

_ERROR_TEXT = {
    "bad_config": "Cấu hình chưa hợp lệ",
    "unreachable": "Không kết nối được tới Pi",
    "timeout": "Hết thời gian chờ Pi",
    "unauthorized": "Pi từ chối token",
    "bad_request": "Pi từ chối dữ liệu gửi lên",
    "server_error": "Lỗi phía Pi",
    "bad_response": "Phản hồi của Pi không hợp lệ",
    "unexpected": "Lỗi không xác định",
}
# Mức hiển thị trên header: tới được Pi nhưng dùng chưa được -> "warn", còn lại "down".
_WARN_KINDS = frozenset({"unauthorized", "bad_request", "server_error", "bad_response"})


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
        self.test_button = QtWidgets.QPushButton("Test connection")
        self.test_button.setProperty("role", "primary")
        self.test_button.clicked.connect(self.test_connection)
        self.text_edit = QtWidgets.QLineEdit()
        self.text_edit.setMaxLength(MAX_TEXT_CHARS)
        self.text_edit.setPlaceholderText("Text gửi thử")
        self.text_edit.returnPressed.connect(self.send_text)
        self.send_button = QtWidgets.QPushButton("Send text")
        self.send_button.clicked.connect(self.send_text)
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
        text_row = QtWidgets.QHBoxLayout()
        text_row.addWidget(self.text_edit, 1)
        text_row.addWidget(self.send_button)
        layout.addLayout(text_row)
        layout.addWidget(self.result_label)

    # ---- hành động từ UI ----
    def test_connection(self) -> None:
        self._start("ping", "")

    def send_text(self) -> None:
        text = self.text_edit.text()
        if not text.strip():
            self._show("Nhập text cần gửi.")
            return
        self._start("echo", text)

    def credentials(self) -> tuple[str, str]:
        return self.host_edit.text().strip(), self.token_edit.text()

    def _start(self, op: str, text: str) -> None:
        host, token = self.credentials()
        if not host:
            self._show("Enter the Raspberry Pi IP address.")
            return

        def request(client: PiHttpClient) -> PiReply:
            return client.ping() if op == "ping" else client.echo(text)

        if self._service.submit(op, host, token, request):
            self._show("Connecting...")

    def _set_busy(self, busy: bool) -> None:
        self.test_button.setEnabled(not busy)
        self.send_button.setEnabled(not busy)

    def _show(self, message: str) -> None:
        self.result_label.setText(message)

    def _save_address(self, host: str) -> None:
        self._settings.setValue("pi/host", host)
        self._settings.sync()  # ghi ngay, phòng khi ứng dụng bị tắt đột ngột

    def _on_finished(self, op: str, host: str, reply: PiReply | None, error: PiError | None) -> None:
        if op not in ("ping", "echo"):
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
            if op == "ping":
                message = (f"[{stamp}] Pi phản hồi ping · {reply.latency_ms:.0f} ms. "
                           "Dùng Send text để thử cả token.")
            else:
                echoed = reply.data.get("echo", "")
                message = (f"[{stamp}] Pi nhận được: {echoed!r} "
                           f"({reply.data.get('len', len(echoed))} ký tự) · "
                           f"{reply.latency_ms:.0f} ms")
            self._save_address(host)
            if op == "ping":
                self.link_state_changed.emit("ok", "CONNECTED")
        self._show(message)
        self.status_message.emit(message)
