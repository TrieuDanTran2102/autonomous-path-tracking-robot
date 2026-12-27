"""Bộ lọc vị trí: an EKF over [x, y, theta, v] fusing gz, wheel speed and the camera pose.

Pure logic: no clock, no threads, no I/O, no numpy. The caller hands every event its time
(seconds on any monotonic clock, here the Pi's receive time) and must feed events in time
order; an event older than the filter is applied at the filter's own time. A late event (the
camera pose, which was captured before it arrived) is applied in order by the caller:
`snapshot()` before each event, `restore()` to the one before the late event's time, then
the late event and every event after it again (see ekf_runner).

  predict : theta' = gz, x' = v cos(theta), y' = v sin(theta), v random walk
  pose    : measures x, y, theta (Mahalanobis gate, re-initialise after repeated rejects)
  wheel   : measures v = (RL + RR) / 2 (no yaw rate from the wheels)

See .scratch/ekf-pose-fusion/spec.md and docs/adr/0006.
"""

from __future__ import annotations

import math
from typing import NamedTuple

from robot_pi.ekf.ekf_config import EkfConfig

_MAX_STEP_S = 0.05      # longer gaps are integrated in steps of at most this
_N = 4                  # [x, y, theta, v]

POSE_ACCEPTED = "accepted"
POSE_REJECTED = "rejected"
POSE_REINITIALIZED = "reinitialized"   # first pose, or the filter was reset from the camera
POSE_IGNORED = "ignored"               # non-finite input


def wrap_angle(angle: float) -> float:
    """Map any angle into (-pi, pi]."""
    wrapped = math.fmod(angle + math.pi, 2 * math.pi)
    if wrapped <= 0:
        wrapped += 2 * math.pi
    return wrapped - math.pi


# -- tiny matrix helpers (lists of lists) ------------------------------------

def _matmul(a, b):
    cols = list(zip(*b))
    return [[sum(x * y for x, y in zip(row, col)) for col in cols] for row in a]


def _transpose(a):
    return [list(row) for row in zip(*a)]


def _identity(n):
    return [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]


def _inverse(a):
    """Gauss-Jordan inverse with partial pivoting; ZeroDivisionError when singular."""
    n = len(a)
    work = [list(row) + _identity(n)[i] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(work[r][col]))
        if abs(work[pivot][col]) < 1e-12:
            raise ZeroDivisionError("singular matrix")
        work[col], work[pivot] = work[pivot], work[col]
        scale = work[col][col]
        work[col] = [value / scale for value in work[col]]
        for row in range(n):
            if row != col and work[row][col] != 0.0:
                factor = work[row][col]
                work[row] = [value - factor * other for value, other in zip(work[row], work[col])]
    return [row[n:] for row in work]


class Estimate(NamedTuple):
    """Pose ước lượng and the health of its sources at the time it was read."""

    x_m: float
    y_m: float
    heading_rad: float
    v_mps: float
    usable: bool
    age_ms: int            # since the filter was last advanced
    camera_age_ms: int     # since the last camera pose it accepted
    gyro_ok: bool
    wheel_ok: bool
    camera_ok: bool


class PositionFilter:
    def __init__(self, config: EkfConfig | None = None) -> None:
        self.config = config or EkfConfig()
        self._gyro_rate = 0.0
        self._last_gyro_at: float | None = None
        self._last_wheel_at: float | None = None
        self.reinitializations = 0       # times the camera had to re-seed a lost filter
        self._reset()

    # -- state -----------------------------------------------------------------

    def _reset(self) -> None:
        self._x = [0.0] * _N
        self._p = [[0.0] * _N for _ in range(_N)]
        self._time = 0.0
        self._last_camera_at: float | None = None
        self._rejected_in_a_row = 0
        self.initialized = False

    def _seed(self, x: float, y: float, heading: float, at: float) -> None:
        c = self.config
        self._x = [x, y, wrap_angle(heading), 0.0]
        self._p = [[0.0] * _N for _ in range(_N)]
        self._p[0][0] = self._p[1][1] = c.pose_xy_noise_m ** 2
        self._p[2][2] = c.pose_heading_noise_rad ** 2
        self._p[3][3] = c.initial_speed_sigma_mps ** 2
        self._time = at
        self._last_camera_at = at
        self._rejected_in_a_row = 0
        self.initialized = True

    def sigma(self) -> tuple[float, float, float, float] | None:
        """One-sigma of x, y, theta, v. Only for logs: the noise behind it is not measured."""
        if not self.initialized:
            return None
        return tuple(math.sqrt(max(self._p[i][i], 0.0)) for i in range(_N))

    # -- gyro and wheel inputs -------------------------------------------------

    def update_yaw_rate(self, gz_rad_s: float, at: float) -> None:
        """gz in rad/s, positive turning left. Held until the next gz sample."""
        if not math.isfinite(gz_rad_s):
            return
        self.predict(at)
        self._gyro_rate = self.config.gyro_sign * gz_rad_s
        self._last_gyro_at = at

    def update_wheel_speed(self, left_mps: float, right_mps: float, at: float) -> None:
        """Rear wheel speeds in m/s as telemetry reports them; only their mean measures v.

        `wheel_sign` turns the telemetry convention into "forward is positive".
        """
        if not (math.isfinite(left_mps) and math.isfinite(right_mps)):
            return
        self.predict(at)
        self._last_wheel_at = at
        if not self.initialized:
            return
        c = self.config
        sigma = c.wheel_speed_noise_mps + c.wheel_turn_noise_gain * abs(self._gyro_rate_now())
        self._correct([[0.0, 0.0, 0.0, 1.0]], [c.wheel_sign * (left_mps + right_mps) / 2.0 - self._x[3]],
                      [sigma ** 2])

    # -- camera pose -------------------------------------------------------------

    def update_pose(self, x_m: float, y_m: float, heading_rad: float, at: float) -> str:
        if not all(math.isfinite(value) for value in (x_m, y_m, heading_rad)):
            return POSE_IGNORED
        self.predict(at)
        if not self.initialized:
            self._seed(x_m, y_m, heading_rad, max(at, self._time))
            return POSE_REINITIALIZED
        c = self.config
        h = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0]]
        residual = [x_m - self._x[0], y_m - self._x[1], wrap_angle(heading_rad - self._x[2])]
        noise = [c.pose_xy_noise_m ** 2, c.pose_xy_noise_m ** 2, c.pose_heading_noise_rad ** 2]
        try:
            distance = self._mahalanobis(h, residual, noise)
        except ZeroDivisionError:
            distance = math.inf
        if distance > c.gate_chi2:
            self._rejected_in_a_row += 1
            if self._rejected_in_a_row >= c.gate_reset_count:
                self.reinitializations += 1
                self._seed(x_m, y_m, heading_rad, self._time)
                return POSE_REINITIALIZED
            return POSE_REJECTED
        self._rejected_in_a_row = 0
        if self._correct(h, residual, noise):
            self._last_camera_at = self._time
        return POSE_ACCEPTED

    # -- prediction ----------------------------------------------------------------

    def _gyro_ok_at(self, when: float) -> bool:
        return (self._last_gyro_at is not None
                and when - self._last_gyro_at <= self.config.gyro_max_age_s)

    def _wheel_ok_at(self, when: float) -> bool:
        return (self._last_wheel_at is not None
                and when - self._last_wheel_at <= self.config.wheel_max_age_s)

    def _gyro_rate_now(self) -> float:
        return self._gyro_rate if self._gyro_ok_at(self._time) else 0.0

    def predict(self, to_time: float) -> None:
        """Advance to `to_time`; a time at or before the filter's own is a no-op."""
        if not self.initialized or not math.isfinite(to_time):
            return
        remaining = to_time - self._time
        while remaining > 1e-9:
            step = min(remaining, _MAX_STEP_S)
            self._step(step)
            remaining -= step
        if to_time > self._time:
            self._time = to_time
        if not self._finite():
            self._reset()

    def _step(self, dt: float) -> None:
        c = self.config
        gyro_ok = self._gyro_ok_at(self._time)
        omega = self._gyro_rate if gyro_ok else 0.0
        theta_noise = (math.hypot(c.gyro_noise_rad_s, c.heading_drift_noise_rad_s)
                       if gyro_ok else c.gyro_missing_noise_rad_s)
        speed_noise = (c.speed_process_noise_mps_s if self._wheel_ok_at(self._time)
                       else c.speed_missing_noise_mps_s)
        x, y, theta, v = self._x
        mid = theta + omega * dt / 2.0
        cos_m, sin_m = math.cos(mid), math.sin(mid)
        self._x = [x + v * cos_m * dt, y + v * sin_m * dt, wrap_angle(theta + omega * dt), v]
        f = _identity(_N)
        f[0][2], f[0][3] = -v * sin_m * dt, cos_m * dt
        f[1][2], f[1][3] = v * cos_m * dt, sin_m * dt
        p = _matmul(_matmul(f, self._p), _transpose(f))
        p[0][0] += c.position_process_noise_m_s ** 2 * dt
        p[1][1] += c.position_process_noise_m_s ** 2 * dt
        p[2][2] += theta_noise ** 2 * dt
        p[3][3] += speed_noise ** 2 * dt
        self._p = p
        self._time += dt

    # -- measurement update --------------------------------------------------------

    def _mahalanobis(self, h, residual, noise) -> float:
        s_inv = _inverse(self._innovation_covariance(h, noise))
        weighted = _matmul(s_inv, [[value] for value in residual])
        return sum(r * w[0] for r, w in zip(residual, weighted))

    def _innovation_covariance(self, h, noise):
        s = _matmul(_matmul(h, self._p), _transpose(h))
        for i, variance in enumerate(noise):
            s[i][i] += variance
        return s

    def _correct(self, h, residual, noise) -> bool:
        """Kalman update (Joseph form). False, and the state untouched, when S is singular."""
        try:
            s_inv = _inverse(self._innovation_covariance(h, noise))
        except ZeroDivisionError:
            return False
        ht = _transpose(h)
        gain = _matmul(_matmul(self._p, ht), s_inv)
        delta = _matmul(gain, [[value] for value in residual])
        state = [self._x[i] + delta[i][0] for i in range(_N)]
        state[2] = wrap_angle(state[2])
        i_kh = [[(1.0 if i == j else 0.0) - sum(gain[i][k] * h[k][j] for k in range(len(h)))
                 for j in range(_N)] for i in range(_N)]
        p = _matmul(_matmul(i_kh, self._p), _transpose(i_kh))
        k_r_kt = _matmul(gain, [[noise[i] * gain[j][i] for j in range(_N)]
                                for i in range(len(noise))])
        p = [[p[i][j] + k_r_kt[i][j] for j in range(_N)] for i in range(_N)]
        p = [[(p[i][j] + p[j][i]) / 2.0 for j in range(_N)] for i in range(_N)]
        self._x, self._p = state, p
        if not self._finite():
            self._reset()
            return False
        return True

    def _finite(self) -> bool:
        return (all(math.isfinite(v) for v in self._x)
                and all(math.isfinite(v) for row in self._p for v in row))

    # -- history for delay compensation ----------------------------------------------

    def snapshot(self) -> tuple:
        """Everything `restore` needs to put the filter back exactly as it is now."""
        return (list(self._x), [row[:] for row in self._p], self._time, self._gyro_rate,
                self._last_gyro_at, self._last_wheel_at, self._last_camera_at,
                self._rejected_in_a_row, self.initialized, self.reinitializations)

    def restore(self, snapshot: tuple) -> None:
        (x, p, self._time, self._gyro_rate, self._last_gyro_at, self._last_wheel_at,
         self._last_camera_at, self._rejected_in_a_row, self.initialized,
         self.reinitializations) = snapshot
        self._x = list(x)
        self._p = [row[:] for row in p]

    # -- reading ----------------------------------------------------------------------

    def estimate(self, now: float) -> Estimate | None:
        """The Pose ước lượng and source health as of `now` (None before the first pose)."""
        if not self.initialized:
            return None
        c = self.config
        camera_age_s = max(0.0, now - self._last_camera_at)
        camera_ok = camera_age_s * 1000.0 <= c.pose_max_age_ms
        return Estimate(
            x_m=self._x[0], y_m=self._x[1], heading_rad=self._x[2], v_mps=self._x[3],
            usable=camera_ok,
            age_ms=int(max(0.0, now - self._time) * 1000),
            camera_age_ms=int(camera_age_s * 1000),
            gyro_ok=self._gyro_ok_at(now), wheel_ok=self._wheel_ok_at(now),
            camera_ok=camera_ok,
        )
