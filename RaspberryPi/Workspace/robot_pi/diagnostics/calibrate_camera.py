"""Replay captured chessboard PNGs to calibrate camera intrinsics offline."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

import cv2

from robot_pi.app.paths import aruco_data_directory
from robot_pi.vision.camera_intrinsics import (
    CalibrationError, Chessboard, find_board_corners, fit_camera,
    reprojection_rms,
)


def _uuid(value: str) -> str:
    try:
        parsed = uuid.UUID(value)
    except ValueError as exc:
        raise CalibrationError(f"invalid UUID: {value}") from exc
    if str(parsed) != value:
        raise CalibrationError(f"UUID must use canonical lowercase form: {value}")
    return value


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CalibrationError(f"cannot read {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise CalibrationError(f"expected a JSON object: {path}")
    return value


def _mark_excluded(path: Path, metadata: dict, reason: str) -> None:
    updated = {**metadata, "selected": False, "exclusion_reason": reason}
    temporary = path.with_name(f".{path.stem}.{uuid.uuid4()}.tmp")
    try:
        temporary.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
        os.replace(temporary, path)
    except OSError as exc:
        raise CalibrationError(f"cannot mark image excluded: {path}: {exc}") from exc
    finally:
        temporary.unlink(missing_ok=True)


def _session_manifest(root: Path, session_id: str) -> dict:
    manifest = _read_json(root / "sessions" / session_id / "session.json")
    mode = manifest.get("camera_mode")
    if (manifest.get("schema_version") != 1 or manifest.get("session_id") != session_id
            or not isinstance(manifest.get("camera_session_id"), str)
            or not manifest["camera_session_id"]
            or not isinstance(mode, dict)
            or type(mode.get("frame_width_px")) is not int
            or type(mode.get("frame_height_px")) is not int
            or mode["frame_width_px"] <= 0 or mode["frame_height_px"] <= 0):
        raise CalibrationError(f"invalid session camera mode: {session_id}")
    return manifest


def _read_mode(root: Path, session_id: str, mode: str, camera_mode: dict,
               camera_session_id: str,
               board: Chessboard) -> tuple[list[tuple[dict, object]], list[dict]]:
    folder = root / "sessions" / session_id / mode
    if not folder.is_dir():
        return [], []
    image_ids = {path.stem for path in folder.glob("*.png")}
    metadata_ids = {path.stem for path in folder.glob("*.json")}
    samples: list[tuple[dict, object]] = []
    rows: list[dict] = []
    for capture_id in sorted(image_ids | metadata_ids):
        png_path = folder / f"{capture_id}.png"
        metadata_path = folder / f"{capture_id}.json"
        row = {"session_id": session_id, "capture_id": capture_id, "mode": mode}
        rows.append(row)
        if not png_path.is_file() or not metadata_path.is_file():
            row.update(status="SKIPPED", reason="incomplete_png_json_pair")
            continue
        try:
            metadata = _read_json(metadata_path)
        except CalibrationError:
            row.update(status="SKIPPED", reason="invalid_metadata_json")
            continue
        if (metadata.get("schema_version") != 1
                or metadata.get("session_id") != session_id
                or metadata.get("capture_id") != capture_id
                or metadata.get("mode") != mode
                or metadata.get("camera_session_id") != camera_session_id
                or metadata.get("file_name") != png_path.name
                or type(metadata.get("selected")) is not bool
                or type(metadata.get("frame_id")) is not int
                or metadata["frame_id"] < 1
                or type(metadata.get("capture_time_ms")) is not int
                or metadata["capture_time_ms"] < 0
                or metadata.get("frame_width_px") != camera_mode["frame_width_px"]
                or metadata.get("frame_height_px") != camera_mode["frame_height_px"]):
            row.update(status="SKIPPED", reason="metadata_or_camera_mode_mismatch")
            continue
        if not metadata["selected"]:
            row.update(status="SKIPPED", reason=metadata.get("exclusion_reason", "not_selected"))
            continue
        image = cv2.imread(str(png_path), cv2.IMREAD_COLOR)
        if image is None or image.shape[:2] != (camera_mode["frame_height_px"],
                                                 camera_mode["frame_width_px"]):
            reason = "invalid_png_or_image_size"
            _mark_excluded(metadata_path, metadata, reason)
            row.update(status="REJECTED", reason=reason)
            continue
        try:
            corners = find_board_corners(image, board)
        except cv2.error as exc:
            raise CalibrationError(f"corner detection failed for {png_path}: {exc}") from exc
        if corners is None:
            reason = "chessboard_corners_not_found"
            _mark_excluded(metadata_path, metadata, reason)
            row.update(status="REJECTED", reason=reason)
            continue
        samples.append((metadata, corners))
        row["status"] = "DETECTED"
    return samples, rows


def _report(version: str, board: Chessboard, camera_mode: dict, fit_rms: float | None,
            rows: list[dict], failure: str | None = None) -> str:
    fit_count = sum(row.get("status") == "USED_FOR_FIT" for row in rows)
    validation_count = sum(row.get("status") == "VALIDATED_ONLY" for row in rows)
    lines = ["# Báo cáo hiệu chuẩn nội tại camera", "",
             f"- Phiên hiệu chuẩn: `{version}`",
             f"- Chessboard: {board.inner_corners_x} × {board.inner_corners_y} góc trong; "
             f"cạnh ô đo: {board.square_size_mm:g} mm",
             f"- Kích thước ảnh: {camera_mode['frame_width_px']} × "
             f"{camera_mode['frame_height_px']} px",
             f"- Trạng thái: {'CALIBRATION_FAILED' if failure else 'CALIBRATED'}",
             f"- RMS fit (px): {fit_rms:.4f}" if fit_rms is not None else
             "- RMS fit (px): chưa có",
             f"- Ảnh dùng để fit: {fit_count}; ảnh validation đánh giá được: {validation_count}",
             "- Chưa có đánh giá độc lập." if validation_count == 0 else
             "- Validation chỉ đánh giá sau fit, không tham gia tính nội tại.",
             "- Chưa áp dụng ngưỡng chấp nhận; cần đo với camera và bản in thật.",
             f"- Nguyên nhân thất bại: {failure}" if failure else "",
             "", "| Bộ ảnh | Phiên | Capture ID | Kết quả | Chi tiết |",
             "| --- | --- | --- | --- | --- |"]
    for row in rows:
        detail = row.get("reason")
        if detail is None and "reprojection_rms_px" in row:
            detail = f"RMS chiếu lại: {row['reprojection_rms_px']:.4f} px"
        lines.append(f"| {row['mode']} | `{row['session_id']}` | `{row['capture_id']}` | "
                     f"{row['status']} | {detail or ''} |")
    return "\n".join(lines) + "\n"


def _write_output(output: Path, report: str, artifact: dict | None = None) -> None:
    try:
        output.mkdir(parents=True, exist_ok=False)
        (output / "report.md").write_text(report, encoding="utf-8")
        if artifact is not None:
            (output / "intrinsics.json").write_text(
                json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except FileExistsError as exc:
        raise CalibrationError(f"calibration version already exists: {output.name}") from exc
    except OSError as exc:
        raise CalibrationError(f"cannot write calibration output: {exc}") from exc


def calibrate(root: Path, session_ids: list[str], version: str, board_path: Path) -> Path:
    output = root / "intrinsics" / version
    if output.exists():
        raise CalibrationError(f"calibration version already exists: {version}")
    board = Chessboard.load(board_path)
    manifests = [_session_manifest(root, session_id) for session_id in session_ids]
    camera_mode = manifests[0]["camera_mode"]
    if any(manifest["camera_mode"] != camera_mode for manifest in manifests[1:]):
        raise CalibrationError("camera_mode_mismatch: selected sessions use different camera modes")
    all_rows: list[dict] = []
    training: list[tuple[dict, object]] = []
    for session_id, manifest in zip(session_ids, manifests):
        camera_session_id = manifest["camera_session_id"]
        samples, rows = _read_mode(root, session_id, "calibration", camera_mode,
                                   camera_session_id, board)
        training.extend(samples)
        all_rows.extend(rows)
    try:
        rms, matrix, distortion = fit_camera(
            board, (camera_mode["frame_width_px"], camera_mode["frame_height_px"]),
            [corners for _, corners in training])
    except CalibrationError as exc:
        for row in all_rows:
            if row.get("status") == "DETECTED":
                row["status"] = "NOT_FITTED"
        _write_output(output, _report(version, board, camera_mode, None, all_rows, str(exc)))
        raise CalibrationError(f"{exc}; report: {output / 'report.md'}") from exc

    validation: list[tuple[dict, object]] = []
    for session_id, manifest in zip(session_ids, manifests):
        samples, rows = _read_mode(root, session_id, "validation", camera_mode,
                                   manifest["camera_session_id"], board)
        validation.extend(samples)
        all_rows.extend(rows)
    fit_ids = {(record["session_id"], record["capture_id"]) for record, _ in training}
    fit_frames = {(record["camera_session_id"], record["frame_id"])
                  for record, _ in training}
    validation_by_id = {(record["session_id"], record["capture_id"]): (record, corners)
                        for record, corners in validation}
    for row in all_rows:
        key = row["session_id"], row["capture_id"]
        if row.get("status") != "DETECTED":
            continue
        if row["mode"] == "calibration" and key in fit_ids:
            row["status"] = "USED_FOR_FIT"
        elif row["mode"] == "validation":
            record, corners = validation_by_id[key]
            if (record["camera_session_id"], record["frame_id"]) in fit_frames:
                reason = "validation_reuses_fit_frame"
                _mark_excluded(root / "sessions" / row["session_id"] /
                               "validation" / f"{row['capture_id']}.json", record, reason)
                row.update(status="REJECTED", reason=reason)
                continue
            try:
                row["reprojection_rms_px"] = reprojection_rms(
                    board, corners, matrix, distortion)
                row["status"] = "VALIDATED_ONLY"
            except CalibrationError as exc:
                reason = str(exc)
                _mark_excluded(root / "sessions" / row["session_id"] /
                               "validation" / f"{row['capture_id']}.json", record, reason)
                row.update(status="REJECTED", reason=reason)
    fit_sources = [{key: record[key] for key in (
        "session_id", "capture_id", "frame_id", "capture_time_ms")}
                   for record, _ in training]
    artifact = {"schema_version": 1, "calibration_version": version,
                "created_time_ms": int(time.time() * 1000),
                "board": board.as_dict(), "camera_mode": camera_mode,
                "camera_matrix": matrix.tolist(),
                "distortion_coefficients": distortion.ravel().tolist(),
                "fit_rms_px": float(rms), "fit_sources": fit_sources,
                "validation": [row for row in all_rows if row["mode"] == "validation"]}
    _write_output(output, _report(version, board, camera_mode, rms, all_rows), artifact)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate Pi camera intrinsics from captured A4 chessboard PNGs")
    parser.add_argument("--data-root", type=Path, default=None,
                        help="ArUco data root (default: PI_ARUCO_DATA_DIR or ~/.local/share/robot-pi/aruco)")
    parser.add_argument("--session-id", action="append", required=True,
                        help="capture session UUID; repeat to combine compatible sessions")
    parser.add_argument("--board", type=Path, help="chessboard JSON (default: <data-root>/chessboard.json)")
    parser.add_argument("--version", default=None, help="new calibration UUID (default: generated)")
    args = parser.parse_args(argv)
    try:
        root = args.data_root or aruco_data_directory()
        session_ids = list(dict.fromkeys(_uuid(value) for value in args.session_id))
        version = _uuid(args.version) if args.version else str(uuid.uuid4())
        output = calibrate(root, session_ids, version, args.board or root / "chessboard.json")
    except (CalibrationError, ValueError, OSError) as exc:
        print(f"CALIBRATION_ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Intrinsics: {output / 'intrinsics.json'}")
    print(f"Report: {output / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
