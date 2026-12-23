"""One USB camera owner for the Pi HTTP preview and future vision consumers."""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import Callable


log = logging.getLogger(__name__)
CAMERA_MAX_FRAME_AGE_MS = 1500


@dataclass(frozen=True)
class CameraConfig:
    device: int | str = 0
    width_px: int | None = None
    height_px: int | None = None
    fps: int | None = None
    preview_fps: int = 10
    jpeg_quality: int = 75
    retry_seconds: float = 2.0

    @classmethod
    def from_env(cls) -> CameraConfig:
        device_text = os.environ.get("PI_CAMERA_DEVICE", "0")
        device = int(device_text) if device_text.isdecimal() else device_text
        config = cls(
            device=device,
            width_px=int(os.environ["PI_CAMERA_WIDTH"]) if "PI_CAMERA_WIDTH" in os.environ else None,
            height_px=int(os.environ["PI_CAMERA_HEIGHT"]) if "PI_CAMERA_HEIGHT" in os.environ else None,
            fps=int(os.environ["PI_CAMERA_FPS"]) if "PI_CAMERA_FPS" in os.environ else None,
            preview_fps=int(os.environ.get("PI_CAMERA_PREVIEW_FPS", "10")),
        )
        if (not config.device and config.device != 0
                or any(value is not None and value < 1 for value in (
                    config.width_px, config.height_px, config.fps
                )) or config.preview_fps < 1):
            raise ValueError("Invalid PI_CAMERA_* configuration")
        return config


@dataclass(frozen=True)
class RawCameraFrame:
    frame_id: int
    captured_at: float  # monotonic, never sent across machines
    capture_time_ms: int
    image: object  # BGR frame; consumers must not mutate it


@dataclass(frozen=True)
class CameraFrame(RawCameraFrame):
    jpeg: bytes


def _open_camera(config: CameraConfig):
    import cv2

    capture = cv2.VideoCapture(config.device)
    if not capture.isOpened():
        capture.release()
        raise RuntimeError(f"Cannot open camera {config.device}")
    if config.width_px is not None:
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, config.width_px)
    if config.height_px is not None:
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, config.height_px)
    if config.fps is not None:
        capture.set(cv2.CAP_PROP_FPS, config.fps)
    return capture


def _encode_jpeg(image: object, quality: int) -> bytes:
    import cv2

    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("Camera JPEG encode failed")
    return encoded.tobytes()


class CameraFeed:
    """Capture once; publish only the latest complete frame under a short lock."""

    def __init__(self, config: CameraConfig, *,
                 opener: Callable[[CameraConfig], object] = _open_camera,
                 encoder: Callable[[object, int], bytes] = _encode_jpeg):
        self.config = config
        self._opener = opener
        self._encoder = encoder
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._latest: CameraFrame | None = None
        self._latest_raw: RawCameraFrame | None = None
        self._failure: str | None = None
        self._next_id = 1

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("camera_already_started")
        self._thread = threading.Thread(target=self._run, name="Pi camera", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            if self._thread.is_alive():
                log.warning("Camera driver has not returned during shutdown")

    def failure(self) -> str | None:
        with self._lock:
            return self._failure

    def status(self) -> dict:
        with self._lock:
            frame = self._latest
        age_ms = None if frame is None else max(0, int((time.monotonic() - frame.captured_at) * 1000))
        return {"online": age_ms is not None and age_ms < CAMERA_MAX_FRAME_AGE_MS,
                "frame_id": None if frame is None else frame.frame_id,
                "frame_age_ms": age_ms}

    def latest(self) -> CameraFrame | None:
        with self._lock:
            frame = self._latest
        if frame is None or (time.monotonic() - frame.captured_at) * 1000 >= CAMERA_MAX_FRAME_AGE_MS:
            return None
        return frame

    def latest_raw(self) -> RawCameraFrame | None:
        with self._lock:
            frame = self._latest_raw
        if frame is None or (time.monotonic() - frame.captured_at) * 1000 >= CAMERA_MAX_FRAME_AGE_MS:
            return None
        return frame

    def _run(self) -> None:
        preview_period = 1.0 / self.config.preview_fps
        while not self._stop.is_set():
            capture = None
            try:
                capture = self._opener(self.config)
                with self._lock:
                    self._failure = None
                next_preview = 0.0
                while not self._stop.is_set():
                    ok, image = capture.read()
                    if self._stop.is_set():
                        break
                    if not ok:
                        raise RuntimeError("Camera read failed")
                    captured_at = time.monotonic()
                    capture_time_ms = time.time_ns() // 1_000_000
                    frame_id = self._next_id
                    self._next_id += 1
                    raw = RawCameraFrame(frame_id, captured_at, capture_time_ms, image)
                    with self._lock:
                        self._latest_raw = raw
                    if captured_at < next_preview:
                        continue
                    jpeg = self._encoder(image, self.config.jpeg_quality)
                    frame = CameraFrame(frame_id, captured_at,
                                        capture_time_ms, image, jpeg)
                    with self._lock:
                        self._latest = frame
                    next_preview = captured_at + preview_period
            except Exception as exc:
                if not self._stop.is_set():
                    failure = f"{type(exc).__name__}: {exc}"
                    with self._lock:
                        changed = failure != self._failure
                        self._failure = failure
                    if changed:
                        log.warning("Camera unavailable: %s", exc)
                    self._stop.wait(self.config.retry_seconds)
            finally:
                if capture is not None:
                    capture.release()
