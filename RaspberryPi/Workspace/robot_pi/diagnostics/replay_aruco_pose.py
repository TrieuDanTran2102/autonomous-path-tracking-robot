"""Replay unmodified pose_test PNGs into versioned camera-pose records."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
import uuid
from pathlib import Path

import cv2
import numpy as np

from robot_pi.app.paths import aruco_data_directory
from robot_pi.vision.aruco_scan import ArucoScanner
from robot_pi.vision.camera_intrinsics import CalibrationError, load_intrinsics
from robot_pi.vision.camera_pose import estimate_camera_pose
from robot_pi.vision.marker_map import MarkerMapError, load_marker_map


def _read_object(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def _ground_truth_error(pose: dict, ground_truth: object) -> dict | None:
    """Only complete independent 3D measurements can become error statistics."""
    if not isinstance(ground_truth, dict):
        return None
    position = ground_truth.get("position_m")
    if not isinstance(position, dict):
        return None
    try:
        measured = np.asarray([position[key] for key in ("x_m", "y_m", "z_m")],
                              np.float64)
        measured_rotation = np.asarray(ground_truth["rotation_map_camera"],
                                       np.float64)
    except (KeyError, TypeError, ValueError):
        return None
    if (measured.shape != (3,) or measured_rotation.shape != (3, 3)
            or not np.isfinite(measured).all() or not np.isfinite(measured_rotation).all()
            or not np.allclose(measured_rotation.T @ measured_rotation, np.eye(3), atol=1e-3)
            or not np.isclose(np.linalg.det(measured_rotation), 1.0, atol=1e-3)):
        return None
    estimated = np.asarray([pose["position_m"][key] for key in ("x_m", "y_m", "z_m")])
    estimated_rotation = np.asarray(pose["rotation_map_camera"])
    delta = measured_rotation.T @ estimated_rotation
    cosine = float(np.clip((np.trace(delta) - 1.0) / 2.0, -1.0, 1.0))
    return {"position_m": float(np.linalg.norm(estimated - measured)),
            "orientation_rad": math.acos(cosine)}


def _null_record(metadata: dict, reason: str, *, map_version: str | None,
                 intrinsics_version: str | None) -> dict:
    return {"schema_version": 1, "status": "POSE_UNAVAILABLE", "reason": reason,
            "pose": None, "camera_session_id": metadata.get("camera_session_id"),
            "frame_id": metadata.get("frame_id"),
            "capture_time_ms": metadata.get("capture_time_ms"), "age_ms": None,
            "map_version": map_version, "intrinsics_version": intrinsics_version,
            "marker_ids_observed": [], "marker_ids_used": [], "candidates": [],
            "reprojection_rms_px": None, "processing_time_ms": 0.0,
            "ground_truth_error": None}


def replay(root: Path, session_id: str, intrinsics_path: Path,
           marker_map_path: Path, run_id: str) -> Path:
    session = root / "sessions" / session_id
    manifest = _read_object(session / "session.json")
    mode = manifest.get("camera_mode")
    if (manifest.get("schema_version") != 1 or manifest.get("session_id") != session_id
            or not isinstance(mode, dict)
            or type(mode.get("frame_width_px")) is not int
            or type(mode.get("frame_height_px")) is not int
            or mode["frame_width_px"] <= 0 or mode["frame_height_px"] <= 0):
        raise ValueError("invalid capture session or camera mode")
    try:
        marker_map = load_marker_map(marker_map_path)
        map_error = None
    except MarkerMapError:
        marker_map = None
        map_error = "MARKER_MAP_INVALID"
    try:
        intrinsics = load_intrinsics(intrinsics_path, mode)
        intrinsics_error = None
    except CalibrationError as exc:
        intrinsics = None
        intrinsics_error = ("INTRINSICS_MISMATCH" if "camera_mode_mismatch" in str(exc)
                            else "INTRINSICS_INVALID")
    scanner = ArucoScanner()
    folder = session / "pose_test"
    names = (set(path.stem for path in folder.glob("*.png"))
             | set(path.stem for path in folder.glob("*.json")))
    records = []
    for capture_id in sorted(names):
        image_path = folder / f"{capture_id}.png"
        metadata_path = folder / f"{capture_id}.json"
        metadata = {}
        if image_path.is_file() and metadata_path.is_file():
            try:
                metadata = _read_object(metadata_path)
            except ValueError:
                pass
        reason = None
        if not image_path.is_file() or not metadata_path.is_file():
            reason = "INCOMPLETE_CAPTURE"
        elif (metadata.get("schema_version") != 1
              or metadata.get("session_id") != session_id
              or metadata.get("capture_id") != capture_id
              or metadata.get("mode") != "pose_test"
              or metadata.get("camera_session_id") != manifest.get("camera_session_id")
              or metadata.get("file_name") != image_path.name
              or type(metadata.get("frame_id")) is not int or metadata["frame_id"] < 1
              or type(metadata.get("capture_time_ms")) is not int
              or type(metadata.get("selected")) is not bool
              or metadata.get("frame_width_px") != mode["frame_width_px"]
              or metadata.get("frame_height_px") != mode["frame_height_px"]):
            reason = "INVALID_CAPTURE_METADATA"
        elif not metadata["selected"]:
            reason = "NOT_SELECTED"
        if reason is None:
            image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
            if (image is None or image.shape[:2] !=
                    (mode["frame_height_px"], mode["frame_width_px"])):
                reason = "INVALID_IMAGE_OR_SIZE"
        if reason is not None:
            record = _null_record(metadata, reason, map_version=(marker_map.version
                                  if marker_map else None), intrinsics_version=(intrinsics.version
                                  if intrinsics else None))
        else:
            scan_started = time.perf_counter()
            try:
                observations = scanner.scan(image)
            except (cv2.error, ValueError, TypeError):
                record = _null_record(metadata, "SCAN_ERROR", map_version=(marker_map.version
                                      if marker_map else None), intrinsics_version=(intrinsics.version
                                      if intrinsics else None))
                record["scan_time_ms"] = (time.perf_counter() - scan_started) * 1000
            else:
                scan_time_ms = (time.perf_counter() - scan_started) * 1000
                record = estimate_camera_pose(
                    observations, frame_id=metadata["frame_id"],
                    capture_time_ms=metadata["capture_time_ms"],
                    camera_session_id=metadata["camera_session_id"],
                    intrinsics=intrinsics, marker_map=marker_map,
                    setup_error=map_error or intrinsics_error)
                if record["pose"] is not None:
                    record["ground_truth_error"] = _ground_truth_error(
                        record["pose"], metadata.get("ground_truth_camera_pose"))
                record["scan_time_ms"] = scan_time_ms
        record.update(session_id=session_id, capture_id=capture_id, source="offline")
        record["scan_time_ms"] = record.get("scan_time_ms")
        record["total_processing_time_ms"] = (
            record["scan_time_ms"] + record["processing_time_ms"]
            if record["scan_time_ms"] is not None else None)
        record["frames_skipped_since_previous"] = None
        records.append(record)
    output = root / "pose_runs" / run_id
    output.mkdir(parents=True, exist_ok=False)
    try:
        lines = "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
        (output / "results.jsonl").write_text(lines, encoding="utf-8")
        successful = sum(record["pose"] is not None for record in records)
        compared = sum(record["ground_truth_error"] is not None for record in records)
        report = (f"# ArUco camera pose replay\n\n- Session: `{session_id}`\n"
                  f"- Map version: `{marker_map.version if marker_map else 'INVALID'}`\n"
                  f"- Intrinsics version: `{intrinsics.version if intrinsics else 'INVALID'}`\n"
                  f"- Frames: {len(records)}; pose available: {successful}; "
                  f"independent comparisons: {compared}\n"
                  "- No acceptance threshold is assigned before measurement on the Pi.\n\n"
                  "| Capture ID | Status | Reason | RMS px |\n"
                  "| --- | --- | --- | --- |\n")
        report += "".join(f"| `{row['capture_id']}` | {row['status']} | "
                          f"{row['reason'] or ''} | "
                          f"{row['reprojection_rms_px'] if row['reprojection_rms_px'] is not None else ''} |\n"
                          for row in records)
        (output / "report.md").write_text(report, encoding="utf-8")
    except OSError:
        for path in output.iterdir():
            path.unlink(missing_ok=True)
        output.rmdir()
        raise
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay saved pose_test PNGs to camera pose")
    parser.add_argument("--data-root", type=Path, default=None)
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--intrinsics", required=True, type=Path)
    parser.add_argument("--marker-map", required=True, type=Path)
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args(argv)
    try:
        session_id = str(uuid.UUID(args.session_id))
        if session_id != args.session_id:
            raise ValueError("session ID must be a canonical UUID")
        run_id = str(uuid.UUID(args.run_id)) if args.run_id else str(uuid.uuid4())
        output = replay(args.data_root or aruco_data_directory(), session_id,
                        args.intrinsics, args.marker_map, run_id)
    except (ValueError, OSError) as exc:
        print(f"POSE_REPLAY_ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Results: {output / 'results.jsonl'}")
    print(f"Report: {output / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
