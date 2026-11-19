"""Camera worker, diagnostic state, waypoint staging, and JSONL logs."""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import cv2

from .config import Config
from .uart import Packet, SerialMonitor
from .vision import PoseEstimator, PoseSample, PoseStatus, load_homography

LOG = logging.getLogger(__name__)


def validate_waypoints(payload: object) -> list[dict]:
    if not isinstance(payload, dict) or set(payload) != {"waypoints"}:
        raise ValueError("Expected only a waypoints array")
    points = payload["waypoints"]
    if not isinstance(points, list) or not 2 <= len(points) <= 256:
        raise ValueError("waypoints must contain 2..256 points")
    result = []
    for index, point in enumerate(points):
        if not isinstance(point, dict) or set(point) != {"x_m", "y_m", "target_speed_mps"}:
            raise ValueError(f"waypoint {index}: expected x_m, y_m, target_speed_mps")
        for field, value in point.items():
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
                raise ValueError(f"waypoint {index}: {field} must be finite")
        if point["target_speed_mps"] <= 0:
            raise ValueError(f"waypoint {index}: target_speed_mps must be positive")
        result.append({field: float(point[field]) for field in ("x_m", "y_m", "target_speed_mps")})
    return result


@dataclass(frozen=True)
class Snapshot:
    status: dict
    pose: dict | None
    metrics: dict
    waypoints: list[dict]
    events: list[dict]


class State:
    def __init__(self, lost_timeout_ms: int, calibrated: bool, log_directory: Path) -> None:
        self._lock = threading.RLock()
        self._lost_timeout_ns = lost_timeout_ms * 1_000_000
        self._calibrated = calibrated
        self._camera = "STARTING"
        self._camera_error: str | None = None
        self._uart = "DISABLED"
        self._uart_error: str | None = None
        self._last_frame_ns: int | None = None
        self._last_pose: PoseSample | None = None
        self._last_status: dict | None = None
        self._preview_jpeg: bytes | None = None
        self._preview_ns: int | None = None
        self._samples: deque[tuple[int, bool]] = deque(maxlen=600)
        self._events: deque[dict] = deque(maxlen=100)
        self._waypoints: list[dict] = []
        self._closed = False
        self._log_error: str | None = None
        log_directory.mkdir(parents=True, exist_ok=True)
        self._log_file = (log_directory / f"pi-{time.strftime('%Y%m%d-%H%M%S')}.jsonl").open(
            "a", encoding="utf-8", buffering=1
        )
        self.log_path = self._log_file.name

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._log_file.close()

    def _record(self, event: dict) -> None:
        with self._lock:
            if self._closed:
                return
            self._events.append(event)
            try:
                self._log_file.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
            except OSError as exc:
                self._log_error = str(exc)
                LOG.error("Log write failed: %s", exc)

    def camera_state(self, state: str, error: str | None = None) -> None:
        with self._lock:
            self._camera, self._camera_error = state, error
        self._record({"type": "camera", "timestamp_ms": time.time_ns() // 1_000_000,
                      "state": state, "error": error})

    def set_calibrated(self, calibrated: bool) -> None:
        with self._lock:
            self._calibrated = calibrated

    def uart_state(self, state: str, error: str | None = None) -> None:
        with self._lock:
            self._uart, self._uart_error = state, error
        self._record({"type": "uart", "timestamp_ms": time.time_ns() // 1_000_000,
                      "state": state, "error": error})

    def uart_status(self, packet: Packet, timestamp_ms: int) -> None:
        event = {"type": "uart_status", "timestamp_ms": timestamp_ms, **packet.to_dict()}
        with self._lock:
            self._last_status = event
        self._record(event)

    def pose(self, sample: PoseSample) -> None:
        with self._lock:
            self._last_pose = sample
            self._last_frame_ns = sample.monotonic_ns
            self._samples.append((sample.monotonic_ns, sample.status is PoseStatus.VALID))
        self._record({"type": "pose", **sample.to_dict()})

    def preview(self, jpeg: bytes, monotonic_ns: int) -> None:
        with self._lock:
            self._preview_jpeg = jpeg
            self._preview_ns = monotonic_ns

    def preview_bytes(self) -> bytes | None:
        with self._lock:
            if self._preview_ns is None or time.monotonic_ns() - self._preview_ns > 2_000_000_000:
                return None
            return self._preview_jpeg

    def stage_waypoints(self, payload: object) -> list[dict]:
        points = validate_waypoints(payload)
        with self._lock:
            self._waypoints = points
        self._record({"type": "waypoints_staged", "timestamp_ms": time.time_ns() // 1_000_000,
                      "count": len(points), "waypoints": points})
        return points

    def snapshot(self) -> Snapshot:
        now_ns = time.monotonic_ns()
        with self._lock:
            last_pose = self._last_pose
            stale = self._last_frame_ns is None or now_ns - self._last_frame_ns >= self._lost_timeout_ns
            pose = last_pose.to_dict() if last_pose is not None else None
            if pose is not None and stale:
                pose["status"] = PoseStatus.POSE_LOST.value
                pose["pose"] = None
                pose["quality"] = 0.0
            recent = [(t, valid) for t, valid in self._samples if now_ns - t <= 5_000_000_000]
            valid_times = [t for t, valid in recent if valid]
            valid_hz = ((len(valid_times) - 1) * 1e9 / (valid_times[-1] - valid_times[0])
                        if len(valid_times) >= 2 and valid_times[-1] > valid_times[0] else 0.0)
            metrics = {"window_s": 5, "valid_count": len(valid_times), "total_count": len(recent),
                       "valid_ratio": len(valid_times) / len(recent) if recent else 0.0,
                       "valid_hz": valid_hz}
            status = {"camera": self._camera, "camera_error": self._camera_error,
                      "camera_stale": stale, "calibrated": self._calibrated,
                      "uart": self._uart, "uart_error": self._uart_error,
                      "last_uart_status": self._last_status,
                      "motion_enabled": False,
                      "motion_reason": "STM32 command dispatch and safety watchdog are not implemented",
                      "waypoint_count": len(self._waypoints), "log_path": self.log_path,
                      "log_error": self._log_error}
            return Snapshot(status, pose, metrics, list(self._waypoints), list(self._events))


class CameraRunner:
    def __init__(self, config: Config, state: State) -> None:
        self.config, self.state = config, state
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=3)

    def _run(self) -> None:
        config = self.config
        try:
            homography = load_homography(config.homography_file)
            estimator = PoseEstimator(
                marker_id=config.marker_id, dictionary=config.dictionary,
                homography=homography,
                offset_forward_m=config.offset_forward_m, offset_left_m=config.offset_left_m,
                filter_options=config.filter_options,
            )
            self.state.set_calibrated(homography is not None)
        except (ValueError, OSError, RuntimeError) as exc:
            self.state.camera_state("CONFIG_ERROR", str(exc))
            return
        while not self._stop.is_set():
            capture = cv2.VideoCapture(config.source)
            try:
                if not capture.isOpened():
                    raise RuntimeError(f"Cannot open camera source {config.source}")
                if isinstance(config.source, int):
                    capture.set(cv2.CAP_PROP_FRAME_WIDTH, config.width_px)
                    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, config.height_px)
                    capture.set(cv2.CAP_PROP_FPS, config.fps)
                estimator.reset(time.monotonic_ns())
                self.state.camera_state("CONNECTED")
                next_preview_ns = 0
                while not self._stop.is_set():
                    ok, frame = capture.read()
                    now_ns = time.monotonic_ns()
                    timestamp_ms = time.time_ns() // 1_000_000
                    if not ok:
                        raise RuntimeError("Camera read failed or video ended")
                    try:
                        sample = estimator.estimate(frame, timestamp_ms, now_ns)
                    except cv2.error as exc:
                        LOG.warning("Frame decode failed: %s", exc)
                        sample = PoseSample(timestamp_ms, now_ns, PoseStatus.INVALID_GEOMETRY, None, 0.0)
                    self.state.pose(sample)
                    if now_ns >= next_preview_ns:
                        try:
                            height, width = frame.shape[:2]
                            preview = (cv2.resize(frame, (960, max(1, round(height * 960 / width))))
                                       if width > 960 else frame)
                            encoded_ok, jpeg = cv2.imencode(".jpg", preview,
                                                             [cv2.IMWRITE_JPEG_QUALITY, 65])
                            if encoded_ok:
                                self.state.preview(jpeg.tobytes(), now_ns)
                        except cv2.error as exc:
                            LOG.warning("Camera preview encode failed: %s", exc)
                        next_preview_ns = now_ns + 500_000_000
            except (RuntimeError, cv2.error) as exc:
                if not self._stop.is_set():
                    self.state.camera_state("OFFLINE", str(exc))
                    self.state.pose(PoseSample(time.time_ns() // 1_000_000, time.monotonic_ns(),
                                               PoseStatus.CAMERA_OFFLINE, None, 0.0))
                    self._stop.wait(config.retry_seconds)
            finally:
                capture.release()
        self.state.camera_state("STOPPED")


class PiService:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.state = State(config.filter_options["lost_timeout_ms"], False, config.log_directory)
        self.camera = CameraRunner(config, self.state)
        self.uart = (SerialMonitor(config.uart_device, config.uart_baud_rate,
                                   config.uart_read_timeout_s, self.state.uart_status,
                                   self.state.uart_state) if config.uart_device else None)

    def start(self) -> None:
        self.camera.start()
        if self.uart:
            self.uart.start()

    def close(self) -> None:
        self.camera.stop()
        if self.uart:
            self.uart.stop()
        self.state.close()
