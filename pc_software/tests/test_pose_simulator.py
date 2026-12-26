"""Pose simulator and the acceptance scenarios, run against an in-process Pi.

The Pi side is the real PiHttpServer, PoseIntake and PoseStore from the Pi workspace on a
random port with a temporary data directory and a fake clock; nothing needs a Pi, a camera
or a real network.
"""

from __future__ import annotations

import json
import math
import threading
from pathlib import Path

import pytest
import requests

from autonomous_robot_pc.communication.http_client import PiHttpClient
from autonomous_robot_pc.pose_simulator import (
    Environment,
    ScenarioError,
    main,
    motion_pose,
    run_scenario,
)

REPO = Path(__file__).resolve().parents[2]
WORKSPACE = REPO / "RaspberryPi" / "Workspace"
SCENARIOS = sorted((REPO / "pc_software" / "pose_scenarios").glob("*.json"))
TOKEN = "test-token"


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


class InProcessPi:
    """Real Pi pose server with a fake clock, a temp data directory and fault switches."""

    def __init__(self, monkeypatch, data_root: Path):
        monkeypatch.syspath_prepend(str(WORKSPACE))
        from robot_pi.api.http_server import PiHttpServer
        from robot_pi.pose.pose_intake import PoseIntake
        from robot_pi.pose.pose_store import PoseStore

        self._intake_type, self._store_type = PoseIntake, PoseStore
        self.data_root = data_root
        self.clock, self.wall = Clock(100.0), Clock(1_800_000_000.0)
        self.network_up = True
        self._http = requests.Session()
        self._http.trust_env = False
        self.intake = self._new_intake()
        self.server = PiHttpServer(("127.0.0.1", 0), TOKEN, pose_intake=self.intake)
        self.port = self.server.server_address[1]
        self._thread = threading.Thread(target=self.server.serve_forever,
                                        kwargs={"poll_interval": 0.02}, daemon=True)
        self._thread.start()

    def _new_intake(self):
        self.store = self._store_type(self.data_root, wall_clock=self.wall)
        return self._intake_type(clock=self.clock, wall_clock=self.wall, recorder=self.store)

    def _transport(self, method, url, **kwargs):
        if not self.network_up:
            raise requests.ConnectionError("network is down")
        return self._http.request(method, url, **kwargs)

    def environment(self) -> Environment:
        def client_factory(token=None):
            return PiHttpClient("127.0.0.1", self.port, TOKEN if token is None else token,
                                transport=self._transport)

        def sleep(seconds):
            self.clock.now += seconds
            self.wall.now += seconds

        def restart_pi():
            self.intake.close()
            self.intake = self._new_intake()
            self.server.pose_intake = self.intake

        return Environment(
            client_factory=client_factory, sleep=sleep, data_root=self.data_root,
            restart_pi=restart_pi, set_network=lambda up: setattr(self, "network_up", up),
            flush_pi=lambda: self.store.flush())

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=2)
        self.intake.close()
        self._http.close()


@pytest.fixture
def pi(monkeypatch, tmp_path):
    server = InProcessPi(monkeypatch, tmp_path)
    yield server
    server.close()


def describe(report):
    return "\n".join(f"{step.index:>2} {step.do:<10} "
                     f"{'ok' if step.ok else 'SKIP' if step.skipped else 'FAIL'} {step.detail}"
                     for step in report.steps)


# -- the acceptance scenarios (D23) ---------------------------------------------------

def test_the_acceptance_set_covers_every_case_decision_d23_names():
    names = {path.stem for path in SCENARIOS}
    assert {"normal_30hz", "marker_missing_and_pose_lost", "seq_faults",
            "session_replaced", "end_of_session", "silence_expires", "network_loss",
            "pi_restart", "bad_token", "malformed_bodies"} <= names


@pytest.mark.parametrize("path", SCENARIOS, ids=lambda path: path.stem)
def test_acceptance_scenario_passes(pi, path):
    report = run_scenario(json.loads(path.read_text(encoding="utf-8")), pi.environment())
    assert report.ok, describe(report)
    assert not any(step.skipped for step in report.steps), describe(report)


def test_the_whole_set_passes_back_to_back_on_one_pi(pi):
    """What an operator does: every scenario in one command against a Pi that is not fresh."""
    from autonomous_robot_pc.pose_simulator import with_unique_session_ids

    environment = pi.environment()
    for path in SCENARIOS * 2:                      # twice, so nothing relies on a fresh Pi
        scenario = with_unique_session_ids(json.loads(path.read_text(encoding="utf-8")))
        report = run_scenario(scenario, environment)
        assert report.ok, f"{path.stem}\n{describe(report)}"


def test_epoch_expectations_are_relative_to_where_the_pi_started(pi):
    pi.intake.submit({"schema_version": 1, "camera_session_id": "earlier", "seq": 1,
                      "capture_time_ms": 1, "status": "MARKER_MISSING", "pose": None,
                      "quality": 0.0})
    scenario = {"name": "delta", "sessions": {"A": "sim-a"}, "steps": [
        {"do": "expect", "pose": {"camera_session_epoch": {"delta": 0}}},
        {"do": "open", "session": "A"},
        {"do": "send", "session": "A", "count": 1, "rate_hz": 30},
        {"do": "expect", "pose": {"camera_session_epoch": {"delta": 1}}},
        {"do": "expect", "pose": {"camera_session_epoch": {"delta": 2}}},
    ]}
    report = run_scenario(scenario, pi.environment())
    assert [step.ok for step in report.steps] == [True, True, True, True, False]
    assert "camera_session_epoch" in report.steps[-1].detail


def test_a_wrong_expectation_is_reported_not_swallowed(pi):
    scenario = {"name": "wrong", "sessions": {"A": "sim-a"}, "steps": [
        {"do": "open", "session": "A"},
        {"do": "send", "session": "A", "count": 3, "rate_hz": 30,
         "motion": {"type": "stationary"}},
        {"do": "expect", "pose": {"state": "ENDED"}},
    ]}
    report = run_scenario(scenario, pi.environment())
    assert not report.ok
    failed = [step for step in report.steps if not step.ok]
    assert [step.do for step in failed] == ["expect"]
    assert "state" in failed[0].detail and "ENDED" in failed[0].detail


def test_a_wrong_post_outcome_is_reported_with_what_the_pi_actually_answered(pi):
    scenario = {"name": "wrong", "sessions": {"A": "sim-a"}, "steps": [
        {"do": "post", "session": "A", "seq": 1, "expect": {"error": "stale_seq"}},
    ]}
    report = run_scenario(scenario, pi.environment())
    assert not report.ok
    assert '"accepted": true' in report.steps[0].detail    # the real answer, not just the diff


def test_a_failed_post_names_the_error_the_pi_returned(pi):
    scenario = {"name": "wrong", "sessions": {"A": "sim-a"}, "steps": [
        {"do": "post", "session": "A", "seq": 1, "token": "wrong"},
    ]}
    report = run_scenario(scenario, pi.environment())
    assert not report.ok
    assert '"kind": "unauthorized"' in report.steps[0].detail


def test_steps_that_need_hooks_the_environment_lacks_are_skipped_not_failed(pi):
    environment = pi.environment()
    environment.restart_pi = None
    environment.set_network = None
    environment.data_root = None
    scenario = {"name": "hooks", "sessions": {"A": "sim-a"}, "steps": [
        {"do": "open", "session": "A"},
        {"do": "send", "session": "A", "count": 2, "rate_hz": 30,
         "motion": {"type": "stationary"}},
        {"do": "restart_pi"},
        {"do": "network", "up": False},
        {"do": "expect", "pose": {"state": "ACTIVE"},
         "files": [{"session": "A", "lines": 2}]},
    ]}
    report = run_scenario(scenario, environment)
    assert report.ok, describe(report)
    assert [step.skipped for step in report.steps] == [False, False, True, True, False]


def test_a_scenario_that_requires_a_missing_hook_is_skipped_whole_not_half_run(pi):
    environment = pi.environment()
    environment.restart_pi = None
    scenario = {"name": "needs-restart", "requires": ["restart_pi"],
                "sessions": {"A": "sim-a"}, "steps": [
                    {"do": "open", "session": "A"},
                    {"do": "restart_pi"},
                    {"do": "expect", "pose": {"state": "NO_SESSION"}}]}
    report = run_scenario(scenario, environment)
    assert report.ok and report.skipped
    assert len(report.steps) == 1 and report.steps[0].skipped
    assert "restart_pi" in report.steps[0].detail
    assert pi.intake.snapshot()["state"] == "NO_SESSION"       # nothing was sent


@pytest.mark.parametrize("path", [p for p in SCENARIOS if p.stem in ("network_loss", "pi_restart")],
                         ids=lambda path: path.stem)
def test_scenarios_that_cannot_run_against_a_real_pi_say_so(path):
    scenario = json.loads(path.read_text(encoding="utf-8"))
    assert set(scenario["requires"]) == {"network_loss": {"set_network"},
                                         "pi_restart": {"restart_pi"}}[path.stem]


def test_cli_reports_a_skipped_scenario_without_failing_the_run(pi, tmp_path, capsys):
    scenario = tmp_path / "needs.json"
    scenario.write_text(json.dumps({"name": "needs", "requires": ["restart_pi"],
                                    "sessions": {"A": "sim-a"}, "steps": []}),
                        encoding="utf-8")
    code = main(["--scenario", str(scenario), "--host", "127.0.0.1", "--port", str(pi.port),
                 "--token", TOKEN])
    assert code == 0
    assert "SKIP" in capsys.readouterr().out


@pytest.mark.parametrize("scenario", [
    {"name": "x", "requires": ["warp_drive"], "steps": []},
    {"name": "x", "requires": "restart_pi", "steps": []},
    {"name": "x", "steps": [{"do": "teleport"}]},
    {"name": "x", "steps": [{"do": "send", "session": "Z", "count": 1}]},
    {"name": "x", "steps": [{"do": "send", "session": "A", "count": 1,
                             "motion": {"type": "spiral"}}]},
    {"name": "x"},
    {"steps": []},
])
def test_a_malformed_scenario_is_a_scenario_error(pi, scenario):
    scenario.setdefault("sessions", {"A": "sim-a"})
    with pytest.raises(ScenarioError):
        run_scenario(scenario, pi.environment())


def test_every_client_the_run_created_is_closed(pi):
    created = []

    class Counting(PiHttpClient):
        closed = 0

        def close(self):
            type(self).closed += 1
            super().close()

    environment = pi.environment()
    make = environment.client_factory

    def factory(token=None):
        client = make(token)
        counting = Counting("127.0.0.1", pi.port, TOKEN, transport=pi._transport)
        client.close()
        created.append(counting)
        return counting

    environment.client_factory = factory
    scenario = {"name": "clients", "sessions": {"A": "sim-a"}, "steps": [
        {"do": "open", "session": "A"},
        {"do": "send", "session": "A", "count": 2, "rate_hz": 30},
        {"do": "post", "session": "A", "seq": "last", "expect": {"ok": True}},
        {"do": "expect", "pose": {"state": "ACTIVE"}}]}
    Counting.closed = 0
    assert run_scenario(scenario, environment).ok
    assert len(created) >= 2 and Counting.closed == len(created)


def test_the_report_carries_latency_statistics_and_dropped_samples(pi):
    scenario = {"name": "stats", "sessions": {"A": "sim-a"}, "steps": [
        {"do": "open", "session": "A"},
        {"do": "send", "session": "A", "count": 20, "rate_hz": 30,
         "motion": {"type": "stationary"}},
    ]}
    report = run_scenario(scenario, pi.environment())
    assert report.ok
    assert report.latency["count"] == 20
    assert 0 <= report.latency["median_ms"] <= report.latency["p95_ms"] <= report.latency["max_ms"]
    assert report.dropped == 0
    assert json.loads(json.dumps(report.as_dict()))["latency"]["count"] == 20


# -- generated motion -----------------------------------------------------------------

def test_stationary_motion_never_moves():
    motion = {"type": "stationary", "x_m": 1.5, "y_m": 0.5, "heading_rad": 1.0}
    assert motion_pose(motion, 0.0) == motion_pose(motion, 9.0) == (1.5, 0.5, 1.0)


def test_line_motion_advances_along_its_heading():
    motion = {"type": "line", "x_m": 1.0, "y_m": 1.0, "heading_rad": math.pi / 2,
              "speed_mps": 0.5}
    x, y, heading = motion_pose(motion, 2.0)
    assert (round(x, 9), round(y, 9), round(heading, 9)) == (1.0, 2.0, round(math.pi / 2, 9))


def test_circle_motion_stays_on_the_circle_and_faces_along_the_tangent():
    motion = {"type": "circle", "cx_m": 2.0, "cy_m": 1.0, "radius_m": 0.5, "speed_mps": 0.25}
    for seconds in (0.0, 1.3, 4.0):
        x, y, heading = motion_pose(motion, seconds)
        assert math.hypot(x - 2.0, y - 1.0) == pytest.approx(0.5)
        angle = math.atan2(y - 1.0, x - 2.0)
        expected = (angle + math.pi / 2 + math.pi) % (2 * math.pi) - math.pi
        assert heading == pytest.approx(expected)
        assert -math.pi < heading <= math.pi


# -- command line ---------------------------------------------------------------------

def tiny_scenario(path: Path) -> Path:
    path.write_text(json.dumps({"name": "tiny", "sessions": {"A": "sim-cli"}, "steps": [
        {"do": "open", "session": "A"},
        {"do": "send", "session": "A", "count": 5, "rate_hz": 200,
         "motion": {"type": "circle", "cx_m": 1.0, "cy_m": 1.0, "radius_m": 0.4,
                    "speed_mps": 0.2}},
        {"do": "expect", "pose": {"state": "ACTIVE", "usable": True,
                                  "camera_session_id": "$A", "latest.seq": 5}},
    ]}), encoding="utf-8")
    return path


def test_cli_runs_a_scenario_and_writes_the_report(pi, tmp_path, capsys):
    scenario = tiny_scenario(tmp_path / "tiny.json")
    report_path = tmp_path / "report.json"
    code = main(["--scenario", str(scenario), "--host", "127.0.0.1", "--port", str(pi.port),
                 "--token", TOKEN, "--report", str(report_path)])
    output = capsys.readouterr().out
    assert code == 0, output
    assert "tiny" in output and "PASS" in output and "median" in output
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["ok"] is True and report["scenarios"][0]["latency"]["count"] == 5


def test_the_same_scenario_can_be_run_twice_against_the_same_pi(pi, tmp_path):
    scenario = tiny_scenario(tmp_path / "tiny.json")
    argv = ["--scenario", str(scenario), "--host", "127.0.0.1", "--port", str(pi.port),
            "--token", TOKEN]
    assert main(argv) == 0      # the run ends its session, which the Pi remembers as ENDED
    assert main(argv) == 0      # fresh ids, so it does not collide with the first run


def test_several_scenarios_in_one_command_do_not_share_session_ids(pi, tmp_path):
    first, second = tiny_scenario(tmp_path / "one.json"), tiny_scenario(tmp_path / "two.json")
    code = main(["--scenario", str(first), "--scenario", str(second), "--host", "127.0.0.1",
                 "--port", str(pi.port), "--token", TOKEN])
    assert code == 0


def test_fixed_ids_keep_the_ids_written_in_the_scenario(pi, tmp_path):
    scenario = tiny_scenario(tmp_path / "tiny.json")
    argv = ["--scenario", str(scenario), "--host", "127.0.0.1", "--port", str(pi.port),
            "--token", TOKEN, "--fixed-ids"]
    assert main(argv) == 0
    assert pi.intake.snapshot()["camera_session_id"] == "sim-cli"
    assert main(argv) == 1      # sim-cli is ENDED on the Pi now


def test_session_placeholders_stand_for_the_ids_in_expectations_and_raw_bodies(pi):
    scenario = {"name": "placeholders", "sessions": {"A": "sim-a", "B": "sim-b"}, "steps": [
        {"do": "open", "session": "A"},
        {"do": "send", "session": "A", "count": 2, "rate_hz": 30},
        {"do": "open", "session": "B"},
        {"do": "send", "session": "B", "count": 1, "rate_hz": 30},
        {"do": "post", "session": "B", "expect": {"ok": True}, "seq": "last+1",
         "body_text": json.dumps({
             "schema_version": 1, "camera_session_id": "$B", "seq": 2,
             "capture_time_ms": 1, "status": "MARKER_MISSING", "pose": None, "quality": 0.0})},
        {"do": "expect", "pose": {"camera_session_id": "$B", "latest.status": "MARKER_MISSING"},
         "files": [{"session": "A", "end_reason": "SUPERSEDED"}]},
    ]}
    report = run_scenario(scenario, pi.environment())
    assert report.ok, describe(report)


def test_cli_exits_non_zero_when_an_expectation_fails(pi, tmp_path, capsys):
    scenario = tiny_scenario(tmp_path / "tiny.json")
    text = scenario.read_text(encoding="utf-8").replace('"latest.seq": 5', '"latest.seq": 99')
    scenario.write_text(text, encoding="utf-8")
    code = main(["--scenario", str(scenario), "--host", "127.0.0.1", "--port", str(pi.port),
                 "--token", TOKEN])
    assert code == 1
    assert "FAIL" in capsys.readouterr().out


def test_cli_with_a_wrong_token_fails_the_run(pi, tmp_path, capsys):
    scenario = tiny_scenario(tmp_path / "tiny.json")
    code = main(["--scenario", str(scenario), "--host", "127.0.0.1", "--port", str(pi.port),
                 "--token", "wrong"])
    assert code == 1


def test_cli_survives_a_console_that_cannot_encode_the_error_text(tmp_path, monkeypatch):
    import io
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        closed_port = sock.getsockname()[1]            # nothing listens here
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    monkeypatch.setattr("sys.stdout", console)
    scenario = tmp_path / "one_read.json"
    scenario.write_text(json.dumps({"name": "one-read", "sessions": {"A": "sim-a"}, "steps": [
        {"do": "expect", "pose": {"state": "NO_SESSION"}}]}), encoding="utf-8")
    code = main(["--scenario", str(scenario), "--host", "127.0.0.1", "--port", str(closed_port),
                 "--token", TOKEN])
    console.flush()
    assert code == 1
    assert b"FAIL" in raw.getvalue()


def test_cli_rejects_a_missing_scenario_file(tmp_path, capsys):
    assert main(["--scenario", str(tmp_path / "nope.json"), "--host", "127.0.0.1"]) == 2
