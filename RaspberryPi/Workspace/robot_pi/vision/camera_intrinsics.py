"""Chessboard camera intrinsics and their versioned, mode-bound artifact."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


class CalibrationError(ValueError):
    """Input or fit failure that an offline operator can correct."""


@dataclass(frozen=True)
class Chessboard:
    inner_corners_x: int
    inner_corners_y: int
    square_size_mm: float

    @classmethod
    def load(cls, path: Path) -> "Chessboard":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CalibrationError(f"cannot read chessboard configuration: {path}: {exc}") from exc
        if not isinstance(data, dict) or data.get("schema_version") != 1:
            raise CalibrationError("chessboard.json must have schema_version 1")
        x, y, size = (data.get("inner_corners_x"), data.get("inner_corners_y"),
                      data.get("square_size_mm"))
        if (type(x) is not int or type(y) is not int or x < 2 or y < 2
                or type(size) not in (int, float) or not math.isfinite(size) or size <= 0):
            raise CalibrationError("chessboard needs inner_corners_x/y >= 2 and measured square_size_mm > 0")
        return cls(x, y, float(size))

    def as_dict(self) -> dict:
        return {"schema_version": 1, "inner_corners_x": self.inner_corners_x,
                "inner_corners_y": self.inner_corners_y,
                "square_size_mm": self.square_size_mm}

    def object_points(self) -> np.ndarray:
        points = np.zeros((self.inner_corners_x * self.inner_corners_y, 3), np.float32)
        points[:, :2] = np.mgrid[0:self.inner_corners_x,
                                0:self.inner_corners_y].T.reshape(-1, 2) * self.square_size_mm
        return points


def find_board_corners(image: np.ndarray, board: Chessboard) -> np.ndarray | None:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    pattern = (board.inner_corners_x, board.inner_corners_y)
    if hasattr(cv2, "findChessboardCornersSB"):
        found, corners = cv2.findChessboardCornersSB(gray, pattern)
    else:
        found, corners = cv2.findChessboardCorners(
            gray, pattern, cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE)
        if found:
            corners = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1),
                (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 30, 0.01))
    return np.asarray(corners, np.float32) if found else None


def fit_camera(board: Chessboard, image_size: tuple[int, int],
               corners: list[np.ndarray]) -> tuple[float, np.ndarray, np.ndarray]:
    if not corners:
        raise CalibrationError("no selected calibration image contains all chessboard corners")
    object_points = [board.object_points() for _ in corners]
    try:
        rms, matrix, distortion, _, _ = cv2.calibrateCamera(
            object_points, corners, image_size, None, None)
    except cv2.error as exc:
        raise CalibrationError(f"camera calibration failed: {exc}") from exc
    if (not math.isfinite(rms) or not np.isfinite(matrix).all()
            or not np.isfinite(distortion).all() or matrix[0, 0] <= 0 or matrix[1, 1] <= 0):
        raise CalibrationError("camera calibration produced non-finite or invalid intrinsics")
    return rms, matrix, distortion


def reprojection_rms(board: Chessboard, corners: np.ndarray,
                     matrix: np.ndarray, distortion: np.ndarray) -> float:
    object_points = board.object_points()
    try:
        found, rotation, translation = cv2.solvePnP(
            object_points, corners, matrix, distortion)
        if not found:
            raise CalibrationError("validation pose could not be estimated")
        projected, _ = cv2.projectPoints(
            object_points, rotation, translation, matrix, distortion)
    except cv2.error as exc:
        raise CalibrationError(f"validation projection failed: {exc}") from exc
    error = float(np.sqrt(np.mean(np.sum((projected - corners) ** 2, axis=2))))
    if not math.isfinite(error):
        raise CalibrationError("validation reprojection error is not finite")
    return error


@dataclass(frozen=True)
class CameraIntrinsics:
    version: str
    camera_mode: dict
    matrix: np.ndarray
    distortion: np.ndarray


def load_intrinsics(path: Path, camera_mode: dict) -> CameraIntrinsics:
    """Reject an artifact captured in a different image mode before use by PnP."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CalibrationError(f"cannot read intrinsics: {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise CalibrationError("intrinsics schema_version must be 1")
    if data.get("camera_mode") != camera_mode:
        raise CalibrationError("camera_mode_mismatch: intrinsics do not match the current camera mode")
    try:
        matrix = np.asarray(data["camera_matrix"], dtype=np.float64)
        distortion = np.asarray(data["distortion_coefficients"], dtype=np.float64)
    except (KeyError, TypeError, ValueError) as exc:
        raise CalibrationError("invalid intrinsics matrix or distortion coefficients") from exc
    if (matrix.shape != (3, 3) or distortion.ndim != 1 or distortion.size < 4
            or not np.isfinite(matrix).all() or not np.isfinite(distortion).all()
            or matrix[0, 0] <= 0 or matrix[1, 1] <= 0):
        raise CalibrationError("invalid intrinsics matrix or distortion coefficients")
    version = data.get("calibration_version")
    if not isinstance(version, str) or not version:
        raise CalibrationError("missing calibration_version")
    return CameraIntrinsics(version, dict(camera_mode), matrix, distortion)
