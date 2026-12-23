"""Persist one fresh Pi camera frame per authenticated capture request."""

from __future__ import annotations

import json
import os
import threading
import uuid
from pathlib import Path

from robot_pi.camera.camera_service import CameraFeed


MODES = frozenset({"calibration", "validation", "pose_test"})


class CaptureError(Exception):
    def __init__(self, code: str, status: int) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


def _uuid(value: object) -> str:
    if not isinstance(value, str):
        raise CaptureError("invalid_capture_request", 400)
    try:
        parsed = uuid.UUID(value)
    except ValueError as exc:
        raise CaptureError("invalid_capture_request", 400) from exc
    if str(parsed) != value:
        raise CaptureError("invalid_capture_request", 400)
    return value


class CaptureArchive:
    """A capture ID is immutable; only completed PNG/JSON pairs can be read."""

    def __init__(self, camera: CameraFeed, camera_session_id: str, data_root: Path) -> None:
        self.camera = camera
        self.camera_session_id = camera_session_id
        self.data_root = data_root
        self._lock = threading.Lock()

    def _request(self, payload: object) -> dict:
        if not isinstance(payload, dict):
            raise CaptureError("invalid_capture_request", 400)
        session_id = _uuid(payload.get("session_id"))
        capture_id = _uuid(payload.get("capture_id"))
        mode = payload.get("mode")
        camera_session = payload.get("expected_camera_session_id")
        width = payload.get("expected_frame_width_px")
        height = payload.get("expected_frame_height_px")
        if (not isinstance(mode, str) or mode not in MODES
                or not isinstance(camera_session, str)
                or type(width) is not int or type(height) is not int
                or width < 1 or height < 1):
            raise CaptureError("invalid_capture_request", 400)
        return {"session_id": session_id, "capture_id": capture_id, "mode": mode,
                "expected_camera_session_id": camera_session,
                "expected_frame_width_px": width, "expected_frame_height_px": height}

    def capture(self, payload: object) -> dict:
        request = self._request(payload)
        session_dir = self.data_root / "sessions" / request["session_id"]
        capture_id = request["capture_id"]
        with self._lock:
            for mode in MODES:
                metadata_file = session_dir / mode / f"{capture_id}.json"
                image_file = metadata_file.with_suffix(".png")
                if metadata_file.exists() or image_file.exists():
                    if not metadata_file.is_file() or not image_file.is_file():
                        raise CaptureError("incomplete_capture", 409)
                    try:
                        record = json.loads(metadata_file.read_text(encoding="utf-8"))
                    except (OSError, ValueError) as exc:
                        raise CaptureError("incomplete_capture", 409) from exc
                    if record.get("request") != request:
                        raise CaptureError("capture_id_conflict", 409)
                    return record

            if request["expected_camera_session_id"] != self.camera_session_id:
                raise CaptureError("camera_session_changed", 409)
            frame = self.camera.latest_raw()
            if frame is None:
                raise CaptureError("no_fresh_frame", 409)
            image = frame.image.copy()
            height, width = image.shape[:2]
            if (width != request["expected_frame_width_px"]
                    or height != request["expected_frame_height_px"]):
                raise CaptureError("camera_mode_changed", 409)
            config = self.camera.config
            camera_mode = {"device": str(config.device), "width_px": config.width_px,
                           "height_px": config.height_px, "fps": config.fps,
                           "frame_width_px": width, "frame_height_px": height}
            manifest_file = session_dir / "session.json"
            if manifest_file.exists():
                try:
                    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    raise CaptureError("invalid_capture_session", 409) from exc
                if (manifest.get("camera_session_id") != self.camera_session_id
                        or manifest.get("camera_mode") != camera_mode):
                    raise CaptureError("camera_mode_changed", 409)
            else:
                manifest = {"schema_version": 1, "session_id": request["session_id"],
                            "camera_session_id": self.camera_session_id,
                            "camera_mode": camera_mode,
                            "created_time_ms": frame.capture_time_ms}
            import cv2

            ok, encoded = cv2.imencode(".png", image)
            if not ok:
                raise CaptureError("png_encode_failed", 500)
            image_file = session_dir / request["mode"] / f"{capture_id}.png"
            metadata_file = image_file.with_suffix(".json")
            record = {"schema_version": 1, "session_id": request["session_id"],
                      "capture_id": capture_id, "mode": request["mode"],
                      "camera_session_id": self.camera_session_id,
                      "frame_id": frame.frame_id, "capture_time_ms": frame.capture_time_ms,
                      "frame_width_px": width, "frame_height_px": height,
                      "file_name": image_file.name, "selected": True, "request": request}
            temporary: list[Path] = []
            try:
                image_file.parent.mkdir(parents=True, exist_ok=True)
                if not manifest_file.exists():
                    temp_manifest = session_dir / f".{capture_id}.session.tmp"
                    temporary.append(temp_manifest)
                    temp_manifest.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
                    os.replace(temp_manifest, manifest_file)
                temp_image = image_file.parent / f".{capture_id}.png.tmp"
                temporary.append(temp_image)
                temp_image.write_bytes(encoded.tobytes())
                temp_metadata = image_file.parent / f".{capture_id}.json.tmp"
                temporary.append(temp_metadata)
                temp_metadata.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
                os.replace(temp_image, image_file)
                os.replace(temp_metadata, metadata_file)
            except OSError as exc:
                for path in (image_file, metadata_file):
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass
                raise CaptureError("capture_storage_failed", 500) from exc
            finally:
                for path in temporary:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass
            return record

    def read_image(self, session_id: str, capture_id: str) -> bytes:
        session_dir = self.data_root / "sessions" / _uuid(session_id)
        capture_id = _uuid(capture_id)
        with self._lock:
            for mode in MODES:
                image_file = session_dir / mode / f"{capture_id}.png"
                metadata_file = image_file.with_suffix(".json")
                if image_file.is_file() and metadata_file.is_file():
                    try:
                        return image_file.read_bytes()
                    except OSError as exc:
                        raise CaptureError("capture_storage_failed", 500) from exc
        raise CaptureError("capture_not_found", 404)
