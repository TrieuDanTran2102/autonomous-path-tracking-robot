"""Nối Phiên camera của PC với `PoseSender`: mỗi phiên một sender, không bao giờ chặn GUI.

Không phụ thuộc Qt. GUI báo mở/mất/đóng phiên, luồng xử lý pose gọi `submit` cho mỗi mẫu,
và GUI đọc `status()` để hiện POSE LINK. Quy tắc (D20): phiên bị Pi từ chối (`SUPERSEDED`) hoặc
sai token (`UNAUTHORIZED`) thì dừng hẳn; không tự mở phiên mới, người vận hành mở lại camera.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import NamedTuple

from autonomous_robot_pc.camera.pose_stream import PoseSample
from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient
from autonomous_robot_pc.communication.pose_sender import PoseLinkState, PoseSender

log = logging.getLogger(__name__)

SHUTDOWN_JOIN_TIMEOUT_S = 5.0


class UplinkStatus(NamedTuple):
    state: str      # OFF, NOT CONFIGURED, IDLE, SENDING, RETRYING, SUPERSEDED, UNAUTHORIZED
    detail: str     # lý do bằng chữ cho người vận hành


_OFF = UplinkStatus("OFF", "no camera session")
_NOT_CONFIGURED = UplinkStatus("NOT CONFIGURED", "Enter the Pi IP and token to send the vehicle pose.")


class PoseUplink:
    def __init__(self, client_factory: Callable[[], PiHttpClient | None]) -> None:
        """`client_factory` trả client tới Pi, hoặc None khi chưa cấu hình IP/token."""
        self._client_factory = client_factory
        self._lock = threading.Lock()
        self._session: str | None = None
        self._sender: PoseSender | None = None
        self._offline = False
        self._status = _OFF
        self._halted: UplinkStatus | None = None   # SUPERSEDED/UNAUTHORIZED: chỉ người vận hành gỡ được
        self._closers: list[threading.Thread] = []

    def status(self) -> UplinkStatus:
        with self._lock:
            return self._status

    # -- vòng đời phiên (gọi từ GUI) ---------------------------------------------------

    def open_session(self, session_id: str) -> None:
        """Phiên mới thay phiên cũ: phiên cũ được đóng nền (gửi /v1/pose/end).

        Sau SUPERSEDED/UNAUTHORIZED, camera tự mở lại không được giành lại phiên trên Pi (D20):
        phiên mới chỉ được gửi sau `close_session()` do người vận hành đóng camera."""
        with self._lock:
            previous = self._detach_locked()
            self._session, self._offline = session_id, False
            if self._halted is not None:
                self._status = self._halted
            else:
                self._status = UplinkStatus("IDLE", "waiting for the first pose sample")
                self._ensure_sender_locked()
        self._close_in_background(previous)

    def camera_lost(self, session_id: str) -> None:
        """Camera ngừng ra khung: Pi nhận CAMERA_OFFLINE cho đến khi có mẫu thật hoặc phiên mới."""
        with self._lock:
            if session_id != self._session:
                return
            self._offline = True
            if self._sender is not None:
                self._sender.set_camera_offline(True)

    def close_session(self) -> None:
        """Người vận hành đóng camera: kết thúc phiên trên Pi mà không chặn người gọi."""
        with self._lock:
            sender = self._detach_locked()
            self._session, self._offline = None, False
            self._status, self._halted = _OFF, None
        self._close_in_background(sender)

    def shutdown(self, timeout: float = SHUTDOWN_JOIN_TIMEOUT_S) -> None:
        self.close_session()
        with self._lock:
            closers, self._closers = self._closers, []
        for thread in closers:
            thread.join(timeout)

    # -- mẫu pose (gọi từ luồng xử lý) -------------------------------------------------

    def submit(self, session_id: str, sample: PoseSample) -> None:
        with self._lock:
            if session_id != self._session:
                return      # mẫu muộn của một phiên đã đóng
            self._ensure_sender_locked()
            sender = self._sender
            self._offline = False
        if sender is not None:
            sender.submit(sample)

    # -- bên trong ---------------------------------------------------------------------

    def _ensure_sender_locked(self) -> None:
        if self._sender is not None or self._session is None or self._halted is not None:
            return
        try:
            client = self._client_factory()
        except PiError as exc:
            log.info("pose uplink: no usable Pi address: %s", exc)
            client = None
        if client is None:
            self._status = _NOT_CONFIGURED
            return
        session = self._session
        sender = PoseSender(client, session, on_state=lambda state: self._on_state(session, state))
        self._sender = sender
        if self._offline:
            sender.set_camera_offline(True)
        sender.start()

    def _detach_locked(self) -> PoseSender | None:
        sender, self._sender = self._sender, None
        return sender

    def _close_in_background(self, sender: PoseSender | None) -> None:
        if sender is None:
            return
        thread = threading.Thread(target=sender.close, name="PoseSender close", daemon=True)
        with self._lock:
            self._closers = [item for item in self._closers if item.is_alive()]
            self._closers.append(thread)
        thread.start()

    def _on_state(self, session_id: str, state: PoseLinkState) -> None:
        with self._lock:
            if session_id != self._session or self._sender is None:
                return
            error = self._sender.last_error
            detail = error.detail if error is not None and error.detail else error.kind if error else ""
            new_status = {
                PoseLinkState.IDLE: UplinkStatus("IDLE", "waiting for the first pose sample"),
                PoseLinkState.SENDING: UplinkStatus("SENDING", "Pi is receiving the vehicle pose"),
                PoseLinkState.RETRYING: UplinkStatus(
                    "RETRYING", f"cannot deliver to the Pi ({detail}); keeping only the newest sample"),
                PoseLinkState.SUPERSEDED: UplinkStatus(
                    "SUPERSEDED", "The Pi no longer accepts this camera session (another dashboard "
                                  "or a newer session took over). Reopen the camera to start a new session."),
                PoseLinkState.UNAUTHORIZED: UplinkStatus(
                    "UNAUTHORIZED", "The Pi rejected the token. Fix the token, then reopen the camera."),
                PoseLinkState.CLOSED: _OFF,
            }.get(state, self._status)
            self._status = new_status
            if state in (PoseLinkState.SUPERSEDED, PoseLinkState.UNAUTHORIZED):
                self._halted = new_status
