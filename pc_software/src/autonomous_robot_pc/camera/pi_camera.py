"""Receive Pi camera frames without blocking the Qt thread."""

from __future__ import annotations

import threading
import time
from queue import Empty, SimpleQueue

import cv2
import numpy as np

from autonomous_robot_pc.camera.camera_stream import CapturedFrame
from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient


class PiCameraWorker:
    POLL_SECONDS = 0.1
    MAX_FRAME_AGE_MS = 1500

    def __init__(self, host: str, token: str, port: int = 8000) -> None:
        self.host, self.token, self.port = host, token, port
        self.events: SimpleQueue[tuple[str, str | None]] = SimpleQueue()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest_frame: CapturedFrame | None = None
        self._last_id = 0
        self._last_frame_at = 0.0
        self._thread = threading.Thread(target=self._run, name="Pi camera HTTP", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def is_alive(self) -> bool:
        return self._thread.is_alive()

    def take_frame(self) -> CapturedFrame | None:
        with self._lock:
            frame, self._latest_frame = self._latest_frame, None
            return frame

    def take_events(self) -> list[tuple[str, str | None]]:
        events = []
        while True:
            try:
                events.append(self.events.get_nowait())
            except Empty:
                return events

    def _run(self) -> None:
        opened = False
        try:
            with PiHttpClient(self.host, self.port, self.token) as client:
                while not self._stop.is_set():
                    requested_at = time.monotonic()
                    try:
                        reply = client.read_camera_frame()
                    except PiError as exc:
                        if exc.kind in ("unauthorized", "bad_config") or (
                            exc.kind == "bad_response" and exc.detail == "HTTP 404"
                        ):
                            self.events.put(("error", str(exc)))
                            return
                        self._stop.wait(self.POLL_SECONDS)
                        continue
                    if self._stop.is_set():
                        return
                    if reply is None:
                        self._stop.wait(self.POLL_SECONDS)
                        continue
                    if reply.frame_id <= self._last_id and (
                        time.monotonic() - self._last_frame_at < 3.0
                    ):
                        self._stop.wait(self.POLL_SECONDS)
                        continue
                    self._last_id = reply.frame_id
                    if (time.monotonic() - requested_at) * 1000 + reply.age_ms >= self.MAX_FRAME_AGE_MS:
                        continue
                    image = cv2.imdecode(np.frombuffer(reply.jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
                    if image is None:
                        self.events.put(("error", "Pi returned an invalid JPEG"))
                        return
                    captured = CapturedFrame(
                        image, reply.capture_time_ms,
                        int((requested_at - reply.age_ms / 1000) * 1_000_000_000),
                    )
                    with self._lock:
                        self._latest_frame = captured
                    self._last_frame_at = time.monotonic()
                    if not opened:
                        opened = True
                        self.events.put(("opened", None))
                    self._stop.wait(self.POLL_SECONDS)
        except (PiError, cv2.error) as exc:
            if not self._stop.is_set():
                self.events.put(("error", str(exc)))
        finally:
            self.events.put(("closed", None))
