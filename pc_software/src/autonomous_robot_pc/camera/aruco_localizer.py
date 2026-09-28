"""ArUco-based vehicle pose estimator."""

from autonomous_robot_pc.models import Pose


def detect_vehicle_pose(frame: object) -> Pose | None:
    """Return the filtered world pose for the configured marker, or None when missing."""
    del frame
    raise NotImplementedError
