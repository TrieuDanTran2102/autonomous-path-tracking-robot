"""Camera intrinsic and floor-plane calibration helpers."""


def pixel_to_world(pixel_x: float, pixel_y: float) -> tuple[float, float]:
    """Convert a pixel location to floor coordinates after homography calibration."""
    del pixel_x, pixel_y
    raise NotImplementedError("Load and apply the calibrated homography from config/camera.yaml")
