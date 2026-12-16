"""Detect ArUco marker IDs and image corners without estimating robot pose."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MarkerObservation:
    marker_id: int
    corners_px: tuple[tuple[float, float], ...]


class ArucoScanner:
    def __init__(self):
        import cv2

        dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        self._detector = cv2.aruco.ArucoDetector(dictionary)

    def scan(self, image: object) -> tuple[MarkerObservation, ...]:
        corners, ids, _rejected = self._detector.detectMarkers(image)
        if ids is None:
            return ()
        return tuple(
            MarkerObservation(
                marker_id=int(marker_id[0]),
                corners_px=tuple((float(x), float(y)) for x, y in marker_corners[0]),
            )
            for marker_id, marker_corners in zip(ids, corners)
        )
