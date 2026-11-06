"""Synthetic overhead-camera frames for testing the PC dashboard without hardware."""

from __future__ import annotations

import math
import time
from collections import deque

import cv2
import numpy as np

from autonomous_robot_pc.camera.camera_stream import CapturedFrame


class DemoCamera:
    WIDTH = 960
    HEIGHT = 540
    FRAME_INTERVAL_NS = 40_000_000
    BACKGROUND = (30, 38, 46)

    def __init__(self, marker_id: int, dictionary_name: str) -> None:
        dictionary_id = getattr(cv2.aruco, dictionary_name, None)
        if dictionary_id is None:
            raise ValueError(f"Unknown ArUco dictionary: {dictionary_name}")
        dictionary = cv2.aruco.getPredefinedDictionary(dictionary_id)
        self.marker = cv2.aruco.generateImageMarker(dictionary, marker_id, 96)
        self.marker_id = marker_id
        self.hidden = False
        self._jump_once = False
        self._active = False
        self._opened_event = False
        self._started_ns = 0
        self._last_frame_ns = 0
        self._trail: deque[tuple[int, int]] = deque(maxlen=100)

    def start(self) -> None:
        self._active = True
        self._opened_event = True
        self._started_ns = time.monotonic_ns()
        self._last_frame_ns = 0
        self._trail.clear()

    def stop(self) -> None:
        self._active = False

    def is_alive(self) -> bool:
        return self._active

    def take_events(self) -> list[tuple[str, str | None]]:
        if self._opened_event:
            self._opened_event = False
            return [("opened", None)]
        return []

    def inject_jump(self) -> None:
        self._jump_once = True

    def take_frame(self) -> CapturedFrame | None:
        if not self._active:
            return None
        now_ns = time.monotonic_ns()
        if self._last_frame_ns and now_ns - self._last_frame_ns < self.FRAME_INTERVAL_NS:
            return None
        elapsed_s = (now_ns - self._started_ns) / 1_000_000_000
        image = self.render_frame(elapsed_s, hidden=self.hidden, jump=self._jump_once)
        self._jump_once = False
        self._last_frame_ns = now_ns
        return CapturedFrame(image, time.time_ns() // 1_000_000, now_ns)

    def render_frame(self, elapsed_s: float, *, hidden: bool = False, jump: bool = False) -> np.ndarray:
        frame = np.full((self.HEIGHT, self.WIDTH, 3), self.BACKGROUND, dtype=np.uint8)
        for x in range(0, self.WIDTH, 80):
            cv2.line(frame, (x, 0), (x, self.HEIGHT), (48, 57, 66), 1)
        for y in range(0, self.HEIGHT, 60):
            cv2.line(frame, (0, y), (self.WIDTH, y), (48, 57, 66), 1)
        cv2.rectangle(frame, (8, 8), (self.WIDTH - 9, self.HEIGHT - 9), (75, 89, 101), 2)
        cv2.putText(
            frame, "DEMO / SIMULATED OVERHEAD CAMERA", (24, 38),
            cv2.FONT_HERSHEY_SIMPLEX, 0.65, (180, 200, 220), 2,
        )

        base_x = self.WIDTH * (0.5 + 0.20 * math.sin(elapsed_s * 0.65))
        base_y = self.HEIGHT * (0.5 + 0.20 * math.sin(elapsed_s * 0.45 + 1.0))
        centre = (round(base_x), round(base_y))
        self._trail.append(centre)
        if len(self._trail) >= 2:
            cv2.polylines(frame, [np.asarray(self._trail, dtype=np.int32)], False, (110, 105, 75), 2)

        if hidden:
            cv2.putText(
                frame, "MARKER HIDDEN - wait for POSE_LOST", (24, self.HEIGHT - 25),
                cv2.FONT_HERSHEY_SIMPLEX, 0.65, (60, 160, 255), 2,
            )
            return frame

        if jump:
            centre = (round(self.WIDTH * 0.82), round(self.HEIGHT * 0.22))
        tile_size = 192
        tile = np.full((tile_size, tile_size, 3), self.BACKGROUND, dtype=np.uint8)
        tile[32:160, 32:160] = 255
        tile[48:144, 48:144] = cv2.cvtColor(self.marker, cv2.COLOR_GRAY2BGR)
        angle_deg = 25.0 * math.sin(elapsed_s * 0.4)
        matrix = cv2.getRotationMatrix2D((96, 96), angle_deg, 1.0)
        rotated = cv2.warpAffine(
            tile, matrix, (tile_size, tile_size), flags=cv2.INTER_NEAREST,
            borderMode=cv2.BORDER_CONSTANT, borderValue=self.BACKGROUND,
        )
        left, top = centre[0] - 96, centre[1] - 96
        frame[top:top + tile_size, left:left + tile_size] = rotated
        if jump:
            cv2.putText(
                frame, "ONE-FRAME POSITION JUMP", (24, self.HEIGHT - 25),
                cv2.FONT_HERSHEY_SIMPLEX, 0.65, (60, 160, 255), 2,
            )
        return frame
