"""Optional live camera-pose logging after observations have been published."""

from __future__ import annotations

import json
import time
from pathlib import Path

from robot_pi.camera.camera_service import CAMERA_MAX_FRAME_AGE_MS, CameraConfig, RawCameraFrame
from robot_pi.vision.aruco_scan import MarkerObservation
from robot_pi.vision.camera_pose import estimate_camera_pose
from robot_pi.vision.pose_inputs import PoseInputs, load_pose_inputs


class ArucoPoseRecorder:
    """Use the same estimator as replay; never own or open a second camera."""

    def __init__(self, *, root: Path, camera_config: CameraConfig, session_id: str,
                 intrinsics_path: Path, marker_map_path: Path):
        self.root = root
        self.camera_config = camera_config
        self.session_id = session_id
        self.intrinsics_path = intrinsics_path
        self.marker_map_path = marker_map_path
        self.output = root / "pose_runs" / f"live_{session_id}.jsonl"
        self._loaded_mode: dict | None = None
        self._inputs: PoseInputs | None = None
        self._last_frame_id: int | None = None

    def _mode(self, frame: RawCameraFrame) -> dict:
        height, width = frame.image.shape[:2]
        config = self.camera_config
        return {"device": str(config.device), "width_px": config.width_px,
                "height_px": config.height_px, "fps": config.fps,
                "frame_width_px": width, "frame_height_px": height}

    def record(self, frame: RawCameraFrame,
               observations: tuple[MarkerObservation, ...], *, scan_error: bool = False,
               scan_time_ms: float = 0.0) -> dict:
        mode = self._mode(frame)
        if mode != self._loaded_mode:
            self._loaded_mode = mode
            self._inputs = load_pose_inputs(self.intrinsics_path, self.marker_map_path, mode)
        assert self._inputs is not None
        age_ms = max(0, int((time.monotonic() - frame.captured_at) * 1000))
        result = estimate_camera_pose(
            observations, frame_id=frame.frame_id,
            capture_time_ms=frame.capture_time_ms, camera_session_id=self.session_id,
            intrinsics=self._inputs.intrinsics, marker_map=self._inputs.marker_map,
            age_ms=age_ms,
            setup_error="SCAN_ERROR" if scan_error else self._inputs.error,
            setup_detail=None if scan_error else self._inputs.detail)
        result["age_ms"] = max(0, int((time.monotonic() - frame.captured_at) * 1000))
        if result["age_ms"] >= CAMERA_MAX_FRAME_AGE_MS and result["pose"] is not None:
            result.update(status="POSE_UNAVAILABLE", reason="STALE_FRAME", pose=None,
                          reprojection_rms_px=None)
        skipped = (None if self._last_frame_id is None else
                   max(0, frame.frame_id - self._last_frame_id - 1))
        self._last_frame_id = frame.frame_id
        result.update(source="live", session_id=None, capture_id=None,
                      scan_time_ms=scan_time_ms,
                      total_processing_time_ms=scan_time_ms + result["processing_time_ms"],
                      frames_skipped_since_previous=skipped)
        self.output.parent.mkdir(parents=True, exist_ok=True)
        with self.output.open("a", encoding="utf-8") as output:
            output.write(json.dumps(result, ensure_ascii=False) + "\n")
        return result
