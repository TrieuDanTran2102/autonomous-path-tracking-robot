"""Frame shared by Pi camera, demo, and pose processing."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class CapturedFrame:
    image: np.ndarray
    timestamp_ms: int
    monotonic_ns: int
