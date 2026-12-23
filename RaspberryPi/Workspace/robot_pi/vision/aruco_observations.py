"""Latest ArUco observations from the one Pi camera feed."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass

from robot_pi.camera.camera_service import CAMERA_MAX_FRAME_AGE_MS, CameraFeed, RawCameraFrame
from robot_pi.vision.aruco_scan import ArucoScanner, MarkerObservation


@dataclass(frozen=True)
class _ScanResult:
    frame: RawCameraFrame
    observations: tuple[MarkerObservation, ...]
    error: bool = False


class ArucoObservationFeed:
    """Scan new published frames in the background; HTTP only reads snapshots."""

    def __init__(self, camera: CameraFeed, *, session_id: str | None = None) -> None:
        self.camera = camera
        self.session_id = session_id or uuid.uuid4().hex
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._result: _ScanResult | None = None

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("aruco_already_started")
        self._thread = threading.Thread(target=self._run, name="Pi ArUco", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def latest(self) -> dict:
        camera_status = self.camera.status()
        with self._lock:
            result = self._result
        if not camera_status["online"]:
            status = "NO_FRESH_FRAME" if camera_status["frame_id"] is not None else "WAITING_FOR_SCAN"
            frame = result.frame if result is not None else None
            observations = ()
        elif result is None:
            status = "WAITING_FOR_SCAN"
            frame = self.camera.latest_raw()
            observations = ()
        else:
            frame = result.frame
            age_ms = max(0, int((time.monotonic() - frame.captured_at) * 1000))
            if age_ms >= CAMERA_MAX_FRAME_AGE_MS:
                status = "NO_FRESH_FRAME"
                observations = ()
            elif result.error:
                status = "SCAN_ERROR"
                observations = ()
            else:
                observations = result.observations
                status = "DETECTED" if observations else "NO_MARKER"

        if frame is None:
            frame_id = camera_status["frame_id"]
            capture_time_ms = None
            age_ms = camera_status["frame_age_ms"]
            width = height = None
        else:
            frame_id = frame.frame_id
            capture_time_ms = frame.capture_time_ms
            age_ms = max(0, int((time.monotonic() - frame.captured_at) * 1000))
            height, width = frame.image.shape[:2]
        return {
            "status": status,
            "camera_session_id": self.session_id,
            "frame_id": frame_id,
            "capture_time_ms": capture_time_ms,
            "age_ms": age_ms,
            "dictionary": "DICT_4X4_50",
            "frame_width_px": width,
            "frame_height_px": height,
            "observations": [
                {"id": item.marker_id, "corners_px": item.corners_px}
                for item in observations
            ],
        }

    def _run(self) -> None:
        scanner = None
        last_frame_id = None
        while not self._stop.is_set():
            frame = self.camera.latest_raw()
            if frame is None or frame.frame_id == last_frame_id:
                self._stop.wait(0.02)
                continue
            last_frame_id = frame.frame_id
            try:
                if scanner is None:
                    scanner = ArucoScanner()
                result = _ScanResult(frame, scanner.scan(frame.image))
            except Exception:
                result = _ScanResult(frame, (), error=True)
                scanner = None
            with self._lock:
                self._result = result
