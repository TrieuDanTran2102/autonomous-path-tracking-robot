"""OpenCV camera capture owned by the PC application."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from queue import Empty, SimpleQueue

import cv2
import numpy as np


CAMERA_BACKENDS = {
    "auto": cv2.CAP_ANY,
    "dshow": cv2.CAP_DSHOW,
    "msmf": cv2.CAP_MSMF,
}


@dataclass(frozen=True, slots=True)
class CapturedFrame:
    image: np.ndarray
    timestamp_ms: int
    monotonic_ns: int


class CameraStream:
    def __init__(
        self, device_index: int = 0, width: int = 0, height: int = 0,
        fps: int = 0, backend: str = "auto",
    ) -> None:
        self.device_index = device_index
        self.width = width
        self.height = height
        self.fps = fps
        self.backend = backend.lower()
        if self.backend not in CAMERA_BACKENDS:
            raise ValueError(f"Unknown camera backend: {backend}")
        self.capture: cv2.VideoCapture | None = None

    def start(self) -> None:
        if self.capture is not None:
            return
        capture = cv2.VideoCapture(self.device_index, CAMERA_BACKENDS[self.backend])
        if not capture.isOpened():
            capture.release()
            raise RuntimeError(
                f"Cannot open camera {self.device_index} with backend {self.backend}. "
                "Check the camera index and close other apps using it."
            )
        if self.width:
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        if self.height:
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        if self.fps:
            capture.set(cv2.CAP_PROP_FPS, self.fps)
        self.capture = capture

    def read(self):
        if self.capture is None:
            raise RuntimeError("Camera is not started")
        ok, frame = self.capture.read()
        if not ok:
            raise RuntimeError("Cannot read camera frame")
        return frame

    def stop(self) -> None:
        if self.capture is not None:
            self.capture.release()
            self.capture = None


class CameraWorker:
    """Keep potentially blocking camera driver calls off the Qt UI thread."""

    def __init__(
        self, device_index: int, width: int, height: int,
        fps: int = 0, backend: str = "auto",
    ) -> None:
        self.stream = CameraStream(device_index, width, height, fps, backend)
        self.events: SimpleQueue[tuple[str, str | None]] = SimpleQueue()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest_frame = None
        self._thread = threading.Thread(target=self._run, name="camera-capture", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def is_alive(self) -> bool:
        return self._thread.is_alive()

    def take_frame(self):
        with self._lock:
            frame = self._latest_frame
            self._latest_frame = None
        return frame

    def take_events(self) -> list[tuple[str, str | None]]:
        events = []
        while True:
            try:
                events.append(self.events.get_nowait())
            except Empty:
                return events

    def _run(self) -> None:
        try:
            self.stream.start()
            if self._stop.is_set():
                return
            self.events.put(("opened", None))
            while not self._stop.is_set():
                frame = self.stream.read()
                captured = CapturedFrame(
                    frame,
                    time.time_ns() // 1_000_000,
                    time.monotonic_ns(),
                )
                if self._stop.is_set():
                    break
                with self._lock:
                    self._latest_frame = captured
        except (RuntimeError, cv2.error) as exc:
            if not self._stop.is_set():
                self.events.put(("error", str(exc)))
        finally:
            self.stream.stop()
            self.events.put(("closed", None))
