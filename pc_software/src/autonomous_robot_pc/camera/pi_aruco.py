"""Poll Pi's latest ArUco observations independently of the JPEG preview."""

from __future__ import annotations

import threading

from autonomous_robot_pc.communication.http_client import (
    ArucoObservationReply,
    PiError,
    PiHttpClient,
)


class PiArucoWorker:
    POLL_SECONDS = 0.1

    def __init__(self, host: str, token: str, port: int = 8000) -> None:
        self.host, self.token, self.port = host, token, port
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._pending: tuple[ArucoObservationReply | None, str | None] | None = None
        self._thread = threading.Thread(target=self._run, name="Pi ArUco HTTP", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def take_result(self) -> tuple[ArucoObservationReply | None, str | None] | None:
        with self._lock:
            pending, self._pending = self._pending, None
            return pending

    def _run(self) -> None:
        try:
            with PiHttpClient(self.host, self.port, self.token) as client:
                while not self._stop.is_set():
                    try:
                        update = (client.read_aruco_observations(), None)
                        delay = self.POLL_SECONDS
                    except PiError as exc:
                        update = (None, str(exc))
                        delay = 0.5
                    if self._stop.is_set():
                        return
                    with self._lock:
                        self._pending = update
                    self._stop.wait(delay)
        except PiError as exc:
            with self._lock:
                self._pending = (None, str(exc))
