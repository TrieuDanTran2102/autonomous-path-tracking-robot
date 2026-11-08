from autonomous_robot_pc.models import Waypoint
from autonomous_robot_pc.path.path_validation import validate_waypoints


def test_valid_path_has_no_errors() -> None:
    path = [
        Waypoint(0, 0.0, 0.0, 0.2),
        Waypoint(1, 1.0, 0.0, 0.2),
    ]
    assert validate_waypoints(path) == []


def test_path_requires_two_points() -> None:
    assert "at least two" in validate_waypoints([Waypoint(0, 0.0, 0.0, 0.2)])[0]


def test_path_rejects_nonfinite_values() -> None:
    path = [Waypoint(0, float("nan"), 0.0, 0.2), Waypoint(1, 1.0, 0.0, float("inf"))]
    errors = validate_waypoints(path)
    assert any("finite coordinates" in error for error in errors)
    assert any("finite positive target speed" in error for error in errors)
