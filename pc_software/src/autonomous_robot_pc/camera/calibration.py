"""Map image pixels to floor coordinates in metres."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass(frozen=True, slots=True)
class CalibrationCheckPoint:
    pixel_x: float
    pixel_y: float
    world_x_m: float
    world_y_m: float


@dataclass(frozen=True, slots=True)
class CalibrationResidual:
    point: CalibrationCheckPoint
    estimated_x_m: float
    estimated_y_m: float
    error_x_m: float
    error_y_m: float
    error_m: float


@dataclass(frozen=True, slots=True)
class CalibrationReport:
    residuals: tuple[CalibrationResidual, ...]
    mean_error_m: float
    rmse_m: float
    max_error_m: float

    @property
    def count(self) -> int:
        return len(self.residuals)


class FloorCalibration:
    def __init__(self, matrix: np.ndarray) -> None:
        matrix = np.asarray(matrix, dtype=np.float64)
        if matrix.shape != (3, 3) or not np.isfinite(matrix).all():
            raise ValueError("Homography must be a finite 3x3 matrix")
        if abs(float(np.linalg.det(matrix))) < 1e-12:
            raise ValueError("Homography is singular")
        self.matrix = matrix
        self.inverse = np.linalg.inv(matrix)

    @classmethod
    def from_corners(
        cls, corners_px: list[tuple[float, float]], width_m: float, height_m: float
    ) -> FloorCalibration:
        """Corners must be clicked top-left, top-right, bottom-right, bottom-left."""
        if (
            len(corners_px) != 4
            or not np.isfinite(corners_px).all()
            or not np.isfinite([width_m, height_m]).all()
            or width_m <= 0
            or height_m <= 0
        ):
            raise ValueError("Four corners and positive floor dimensions are required")
        source = np.asarray(corners_px, dtype=np.float32)
        target = np.asarray(
            [(0, height_m), (width_m, height_m), (width_m, 0), (0, 0)],
            dtype=np.float32,
        )
        return cls(cv2.getPerspectiveTransform(source, target))

    def pixel_to_world(self, x: float, y: float) -> tuple[float, float]:
        point = cv2.perspectiveTransform(
            np.array([[[x, y]]], dtype=np.float64), self.matrix
        )[0, 0]
        return float(point[0]), float(point[1])

    def world_to_pixel(self, x: float, y: float) -> tuple[float, float]:
        point = cv2.perspectiveTransform(
            np.array([[[x, y]]], dtype=np.float64), self.inverse
        )[0, 0]
        return float(point[0]), float(point[1])

    def save(self, path: Path) -> None:
        np.save(path, self.matrix)

    @classmethod
    def load(cls, path: Path) -> FloorCalibration:
        return cls(np.load(path, allow_pickle=False))


def evaluate_calibration(
    calibration: FloorCalibration, points: list[CalibrationCheckPoint]
) -> CalibrationReport:
    """Compare mapped pixels with independently measured floor coordinates."""
    if not points:
        raise ValueError("At least one independent check point is required")
    residuals: list[CalibrationResidual] = []
    for point in points:
        values = (point.pixel_x, point.pixel_y, point.world_x_m, point.world_y_m)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Check point coordinates must be finite")
        estimated_x, estimated_y = calibration.pixel_to_world(point.pixel_x, point.pixel_y)
        if not math.isfinite(estimated_x) or not math.isfinite(estimated_y):
            raise ValueError("Homography produced an invalid coordinate")
        error_x = estimated_x - point.world_x_m
        error_y = estimated_y - point.world_y_m
        residuals.append(
            CalibrationResidual(
                point, estimated_x, estimated_y, error_x, error_y,
                math.hypot(error_x, error_y),
            )
        )
    distances = [residual.error_m for residual in residuals]
    return CalibrationReport(
        tuple(residuals),
        sum(distances) / len(distances),
        math.sqrt(sum(error * error for error in distances) / len(distances)),
        max(distances),
    )


def save_calibration_report(path: Path, report: CalibrationReport) -> None:
    """Write each point and its residual so measurements can be reviewed later."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = (
        "pixel_x", "pixel_y", "world_x_m", "world_y_m", "estimated_x_m",
        "estimated_y_m", "error_x_m", "error_y_m", "error_m",
    )
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for residual in report.residuals:
            writer.writerow(
                {
                    "pixel_x": residual.point.pixel_x,
                    "pixel_y": residual.point.pixel_y,
                    "world_x_m": residual.point.world_x_m,
                    "world_y_m": residual.point.world_y_m,
                    "estimated_x_m": residual.estimated_x_m,
                    "estimated_y_m": residual.estimated_y_m,
                    "error_x_m": residual.error_x_m,
                    "error_y_m": residual.error_y_m,
                    "error_m": residual.error_m,
                }
            )
