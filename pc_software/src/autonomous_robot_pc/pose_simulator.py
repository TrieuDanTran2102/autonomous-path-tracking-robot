"""Bộ giả lập Pose xe: phát pose giả có lỗi chủ ý để nghiệm thu phía Pi mà không cần camera.

    python -m autonomous_robot_pc.pose_simulator --scenario pose_scenarios/normal_30hz.json \\
        --host 192.168.1.50 --token <PI_API_TOKEN>

Kịch bản là JSON: `{"name", "sessions": {"A": "<camera_session_id>"}, "steps": [...]}`.
Mỗi bước có `do` là một trong:

- `open` / `close` (`session`): mở hoặc đóng một `PoseSender` (đóng thì gọi /v1/pose/end).
- `send` (`session`, `count`, `rate_hz`, `motion`, `status`): gửi `count` mẫu qua `PoseSender`.
  `motion` là `stationary`, `line` hoặc `circle` (xem `motion_pose`).
- `post` (`session`, `seq`, `status`, `fields`, `pad_bytes`, `body_text`, `token`, `expect`):
  gửi một gói thô để tiêm lỗi. `seq` là số, hoặc "last"/"last+N"/"last-N" so với `seq`
  mới nhất của `PoseSender` cùng phiên. `expect` so với `{ok, error, kind, duplicate, ...}`.
- `end` (`session`, `expect`): gọi /v1/pose/end trực tiếp, không qua `PoseSender`.
- `wait` (`seconds`), `network` (`up`), `restart_pi`: thời gian trôi, mất/có mạng, Pi khởi động
  lại. Hai bước sau chỉ chạy được khi môi trường có móc tương ứng (test trong tiến trình).
  Kịch bản dùng chúng khai báo `"requires": ["set_network"]` hoặc `["restart_pi"]` để bị
  bỏ qua nguyên kịch bản (`SKIP`) với Pi thật, thay vì chạy dở và báo FAIL oan.
- `expect` (`pose`, `sender`, `files`): so `GET /v1/pose` (khóa có thể có dạng `latest.seq`;
  giá trị `{"delta": n}` nghĩa là giá trị lúc bắt đầu kịch bản cộng n, dùng cho
  `camera_session_epoch` vì Pi không nhất thiết vừa khởi động),
  trạng thái POSE LINK của từng `PoseSender`, và nội dung `pose_sessions/<id>/` (chỉ khi có
  `--data-root`).

Trong `expect`, `post.fields` và `post.body_text`, `$A`, `$B`... là camera_session_id thật của
phiên đó. Mặc định bộ giả lập thêm hậu tố ngẫu nhiên vào mọi id (`--fixed-ids` để tắt) nên có
thể chạy lại, hoặc chạy nhiều kịch bản liền nhau, mà không phải khởi động lại Pi.

Số đo độ trễ là thời gian một lần POST (gửi → nhận phản hồi), không phải một chiều.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from autonomous_robot_pc.camera.pose_stream import PoseSample, PoseStatus
from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient
from autonomous_robot_pc.communication.pose_sender import PoseSender, summarize_latency_ms
from autonomous_robot_pc.models import Pose

CAPTURE_EPOCH_MS = 1_700_000_000_000
DEFAULT_POSE = {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5}
HOOKS = ("restart_pi", "set_network", "flush_pi")
STEPS = ("open", "close", "send", "post", "end", "wait", "network", "restart_pi", "expect")


class ScenarioError(ValueError):
    """Kịch bản sai cấu trúc; không phải lỗi của Pi."""


# -- chuyển động giả -----------------------------------------------------------------

def _wrap(angle: float) -> float:
    return math.atan2(math.sin(angle), math.cos(angle))


def motion_pose(motion: dict, seconds: float) -> tuple[float, float, float]:
    """(x_m, y_m, heading_rad) sau `seconds` giây; heading nằm trong (-pi, pi]."""
    kind = motion.get("type", "stationary")
    if kind == "stationary":
        return (motion.get("x_m", 1.0), motion.get("y_m", 1.0),
                _wrap(motion.get("heading_rad", 0.0)))
    if kind == "line":
        heading = motion.get("heading_rad", 0.0)
        distance = motion.get("speed_mps", 0.2) * seconds
        return (motion.get("x_m", 0.0) + distance * math.cos(heading),
                motion.get("y_m", 0.0) + distance * math.sin(heading), _wrap(heading))
    if kind == "circle":
        radius = motion.get("radius_m", 0.5)
        angle = motion.get("angle0_rad", 0.0) + motion.get("speed_mps", 0.2) / radius * seconds
        return (motion.get("cx_m", 1.0) + radius * math.cos(angle),
                motion.get("cy_m", 1.0) + radius * math.sin(angle), _wrap(angle + math.pi / 2))
    raise ScenarioError(f"unknown motion type: {kind!r}")


# -- môi trường và kết quả -----------------------------------------------------------

@dataclass
class Environment:
    """Những gì kịch bản cần từ bên ngoài. Móc nào None thì bước cần nó được báo SKIP."""

    client_factory: Callable[..., PiHttpClient]      # (token=None) -> client
    sleep: Callable[[float], None] = time.sleep
    data_root: Path | None = None                     # gốc dữ liệu của Pi, nếu đọc được
    restart_pi: Callable[[], None] | None = None
    set_network: Callable[[bool], None] | None = None
    flush_pi: Callable[[], None] | None = None


@dataclass
class StepResult:
    index: int
    do: str
    ok: bool
    detail: str = ""
    skipped: bool = False


@dataclass
class Report:
    name: str
    steps: list[StepResult] = field(default_factory=list)
    latency: dict = field(default_factory=dict)
    dropped: int = 0
    skipped: bool = False     # cả kịch bản bị bỏ qua vì môi trường thiếu móc nó cần

    @property
    def ok(self) -> bool:
        return all(step.ok for step in self.steps)

    def as_dict(self) -> dict:
        return {"name": self.name, "ok": self.ok, "skipped": self.skipped,
                "latency": self.latency,
                "dropped": self.dropped,
                "steps": [{"index": s.index, "do": s.do, "ok": s.ok, "skipped": s.skipped,
                           "detail": s.detail} for s in self.steps]}


# -- chạy kịch bản -------------------------------------------------------------------

def _validate(scenario: object) -> dict:
    if not isinstance(scenario, dict) or not isinstance(scenario.get("name"), str):
        raise ScenarioError("scenario needs a string `name`")
    steps = scenario.get("steps")
    if not isinstance(steps, list):
        raise ScenarioError("scenario needs a `steps` list")
    requires = scenario.get("requires", [])
    if not isinstance(requires, list) or not set(requires) <= set(HOOKS):
        raise ScenarioError(f"`requires` must be a list drawn from {', '.join(HOOKS)}")
    sessions = scenario.get("sessions")
    if sessions is not None and (not isinstance(sessions, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in sessions.items())):
        raise ScenarioError("`sessions` must map names to camera_session_id strings")
    for index, step in enumerate(steps):
        if not isinstance(step, dict) or step.get("do") not in STEPS:
            raise ScenarioError(f"step {index}: `do` must be one of {', '.join(STEPS)}")
        name = step.get("session")
        if name is not None and sessions is not None and name not in sessions:
            raise ScenarioError(f"step {index}: unknown session {name!r}")
        if isinstance(step.get("motion"), dict):
            motion_pose(step["motion"], 0.0)   # rejects an unknown motion type early
    return scenario


def _resolve(value, session_ids: dict[str, str]):
    """Thay `$A`, `$B`... bằng camera_session_id thật trong mọi chuỗi của bước."""
    if isinstance(value, str):
        for name in sorted(session_ids, key=len, reverse=True):
            value = value.replace(f"${name}", session_ids[name])
        return value
    if isinstance(value, dict):
        return {key: _resolve(item, session_ids) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve(item, session_ids) for item in value]
    return value


def with_unique_session_ids(scenario: dict) -> dict:
    """Bản sao kịch bản với mọi camera_session_id thêm hậu tố ngẫu nhiên.

    Pi nhớ phiên đã `ENDED` hoặc bị thay, nên chạy lại cùng id sẽ bị 409; hậu tố tránh
    việc phải khởi động lại Pi giữa hai lần chạy."""
    sessions = scenario.get("sessions")
    if not isinstance(sessions, dict):
        return scenario
    suffix = uuid.uuid4().hex[:6]
    return {**scenario, "sessions": {name: f"{sid}-{suffix}" for name, sid in sessions.items()}}


def _lookup(data: object, dotted: str):
    for part in dotted.split("."):
        if not isinstance(data, dict) or part not in data:
            return None
        data = data[part]
    return data


def _mismatches(actual: dict, expected: dict, lookup: bool = True,
                baseline: dict | None = None) -> list[str]:
    """So `actual` với `expected`. Giá trị mong đợi có thể là `{"min", "max"}` (khoảng) hoặc
    `{"delta": n}` (bằng giá trị lúc bắt đầu kịch bản cộng n; Pi không nhất thiết còn mới)."""
    problems = []
    for key, want in expected.items():
        got = _lookup(actual, key) if lookup else actual.get(key)
        if isinstance(want, dict) and set(want) == {"delta"}:
            start = _lookup(baseline, key) if baseline else None
            if type(start) is not int:
                problems.append(f"{key}: no starting value to add {want['delta']} to")
                continue
            if got != start + want["delta"]:
                problems.append(f"{key}: expected {start} + {want['delta']} = "
                                f"{start + want['delta']}, got {got!r}")
            continue
        if isinstance(want, dict) and want and want.keys() <= {"min", "max"}:
            fits = isinstance(got, (int, float)) and want.get("min", -math.inf) <= got <= want.get(
                "max", math.inf)
        else:
            fits = got == want
        if not fits:
            problems.append(f"{key}: expected {want!r}, got {got!r}")
    return problems


class _Run:
    def __init__(self, scenario: dict, env: Environment) -> None:
        self.env = env
        self.report = Report(scenario["name"])
        ids = scenario.get("sessions")
        self.session_ids = dict(ids) if ids is not None else {}
        self.auto_sessions = ids is None
        self.senders: dict[str, PoseSender] = {}
        self.elapsed: dict[str, float] = {}
        self.clients: dict[str | None, PiHttpClient] = {}
        self.sender_clients: list[PiHttpClient] = []
        self.baseline: dict | None = None

    def client(self, token: str | None = None) -> PiHttpClient:
        if token not in self.clients:
            self.clients[token] = self.env.client_factory(token)
        return self.clients[token]

    def session_id(self, name: str | None) -> str:
        name = name or "A"
        if name not in self.session_ids:
            if not self.auto_sessions:
                raise ScenarioError(f"unknown session {name!r}")
            self.session_ids[name] = f"sim-{uuid.uuid4().hex[:8]}"
        return self.session_ids[name]

    def sender(self, name: str | None) -> PoseSender:
        name = name or "A"
        if name not in self.senders:
            raise ScenarioError(f"session {name!r} is not open; add an `open` step first")
        return self.senders[name]

    def execute(self, steps: list[dict]) -> Report:
        try:
            try:   # trạng thái Pi lúc bắt đầu, để so các giá trị tương đối (`delta`)
                self.baseline = self.client().read_pose().data
            except PiError:
                self.baseline = None
            for index, step in enumerate(steps):
                do = step["do"]
                step = _resolve(step, self.session_ids)
                try:
                    ok, detail, skipped = getattr(self, f"_do_{do}")(step)
                except PiError as exc:
                    ok, detail, skipped = False, f"{exc.kind}: {exc.detail}", False
                self.report.steps.append(StepResult(index, do, ok, detail, skipped))
        finally:
            self._finish()
        return self.report

    def _finish(self) -> None:
        latencies, dropped = [], 0
        for sender in self.senders.values():
            sender.close()
            stats = sender.stats()
            latencies += stats["latencies_ms"]
            dropped += stats["dropped"]
        for client in [*self.clients.values(), *self.sender_clients]:
            client.close()
        self.report.latency = summarize_latency_ms(latencies)
        self.report.dropped = dropped

    # -- bước ---------------------------------------------------------------------

    def _do_open(self, step):
        name = step.get("session", "A")
        if name in self.senders:
            raise ScenarioError(f"session {name!r} is already open")
        client = self.env.client_factory()
        self.sender_clients.append(client)
        sender = PoseSender(client, self.session_id(name))
        sender.start()
        self.senders[name] = sender
        self.elapsed[name] = 0.0
        return True, f"{name} = {self.session_id(name)}", False

    def _do_close(self, step):
        self.sender(step.get("session")).close()
        return True, "", False

    def _do_send(self, step):
        name = step.get("session", "A")
        sender = self.sender(name)
        count, rate = int(step.get("count", 1)), float(step.get("rate_hz", 30.0))
        motion, status = step.get("motion", {"type": "stationary"}), step.get("status", "VALID")
        try:
            pose_status = PoseStatus(status)
        except ValueError:
            raise ScenarioError(f"unknown status {status!r}") from None
        for _ in range(count):
            t = self.elapsed[name]
            pose = None
            if pose_status is PoseStatus.VALID:
                x, y, heading = motion_pose(motion, t)
                pose = Pose(x, y, heading, CAPTURE_EPOCH_MS + int(t * 1000))
            sender.submit(PoseSample(CAPTURE_EPOCH_MS + int(t * 1000), time.monotonic_ns(),
                                     pose, pose_status, float(step.get("quality", 0.9))))
            sender.drain()
            self.env.sleep(1.0 / rate)
            self.elapsed[name] = t + 1.0 / rate
        return True, f"{count} x {status} on {name}, sender {sender.state.value}", False

    def _seq(self, value, name) -> int:
        if isinstance(value, int):
            return value
        match = re.fullmatch(r"last([+-]\d+)?", str(value))
        if match is None:
            raise ScenarioError(f"bad seq {value!r}")
        return self.sender(name).stats()["seq"] + int(match.group(1) or 0)

    def _outcome(self, call) -> dict:
        try:
            reply = call()
        except PiError as exc:
            return {"ok": False, "error": exc.code, "kind": exc.kind}
        return {"ok": True, **reply.data}

    def _do_post(self, step):
        name = step.get("session", "A")
        status = step.get("status", "VALID")
        payload = {"schema_version": 1, "camera_session_id": self.session_id(name),
                   "seq": self._seq(step.get("seq", 1), name),
                   "capture_time_ms": CAPTURE_EPOCH_MS, "status": status,
                   "pose": dict(DEFAULT_POSE) if status == "VALID" else None, "quality": 0.9}
        payload.update(step.get("fields", {}))
        if "pad_bytes" in step:
            payload["pad"] = "x" * int(step["pad_bytes"])
        body = (step["body_text"].encode("utf-8") if "body_text" in step
                else json.dumps(payload).encode("utf-8"))
        client = self.client(step.get("token"))
        outcome = self._outcome(lambda: client.post_pose_raw(body))
        return self._check_outcome(outcome, step)

    def _do_end(self, step):
        client = self.client()
        outcome = self._outcome(lambda: client.end_pose_session(self.session_id(step.get("session"))))
        return self._check_outcome(outcome, step)

    def _check_outcome(self, outcome, step):
        problems = _mismatches(outcome, step.get("expect", {"ok": True}), lookup=False)
        if problems:   # kèm câu trả lời thật của Pi, để biết vì sao sai mà không phải đoán
            return False, "; ".join(problems) + f" | Pi answered {json.dumps(outcome)}", False
        return True, json.dumps(outcome), False

    def _do_wait(self, step):
        self.env.sleep(float(step.get("seconds", 0)))
        return True, "", False

    def _do_network(self, step):
        if self.env.set_network is None:
            return True, "needs an in-process Pi", True
        self.env.set_network(bool(step.get("up", True)))
        return True, "up" if step.get("up", True) else "down", False

    def _do_restart_pi(self, step):
        if self.env.restart_pi is None:
            return True, "needs an in-process Pi", True
        self.env.restart_pi()
        return True, "", False

    def _do_expect(self, step):
        problems, notes = [], []
        if "pose" in step:
            snapshot = self.client().read_pose().data
            problems += _mismatches(snapshot, step["pose"], baseline=self.baseline)
        for name, want in step.get("sender", {}).items():
            got = self.sender(name).state.value
            if got != want:
                problems.append(f"sender {name}: expected {want!r}, got {got!r}")
        for check in step.get("files", []):
            if self.env.data_root is None:
                notes.append("files not checked (no --data-root)")
                break
            problems += self._check_files(check)
        return not problems, "; ".join(problems + notes), False

    def _check_files(self, check: dict) -> list[str]:
        if self.env.flush_pi is not None:
            self.env.flush_pi()
        folder = Path(self.env.data_root) / "pose_sessions" / self.session_id(check["session"])
        try:
            lines = (folder / "pose.jsonl").read_text(encoding="utf-8").splitlines()
            meta = json.loads((folder / "session.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return [f"{check['session']}: cannot read {folder}: {exc}"]
        expected = {key: value for key, value in check.items() if key not in ("session", "lines")}
        label = check["session"]
        problems = [f"{label} {problem}" for problem in _mismatches(meta, expected, lookup=False)]
        if "lines" in check and len(lines) != check["lines"]:
            problems.append(f"{label} lines: expected {check['lines']!r}, got {len(lines)}")
        return problems


def run_scenario(scenario: dict, env: Environment) -> Report:
    scenario = _validate(scenario)
    missing = [hook for hook in scenario.get("requires", []) if getattr(env, hook) is None]
    if missing:   # nửa kịch bản chạy với Pi thật sẽ báo FAIL oan, nên bỏ qua nguyên kịch bản
        report = Report(scenario["name"], skipped=True)
        report.steps.append(StepResult(0, "scenario", True, "needs " + ", ".join(missing)
                                       + " (only available against an in-process Pi)", True))
        return report
    return _Run(scenario, env).execute(scenario["steps"])


# -- dòng lệnh -----------------------------------------------------------------------

def _print_report(report: Report) -> None:
    verdict = "SKIP" if report.skipped else "PASS" if report.ok else "FAIL"
    print(f"== {report.name}: {verdict}")
    for step in report.steps:
        mark = "SKIP" if step.skipped else "ok" if step.ok else "FAIL"
        if mark != "ok" or step.detail:
            print(f"  [{step.index:>2}] {step.do:<10} {mark:<4} {step.detail}")
    latency = report.latency
    if latency.get("count"):
        print(f"  POST round trip over {latency['count']} samples: "
              f"median {latency['median_ms']:.1f} ms, p95 {latency['p95_ms']:.1f} ms, "
              f"max {latency['max_ms']:.1f} ms; dropped {report.dropped}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m autonomous_robot_pc.pose_simulator",
                                     description=__doc__.split("\n\n")[0])
    parser.add_argument("--scenario", action="append", required=True, type=Path,
                        help="file kịch bản JSON; có thể lặp lại")
    parser.add_argument("--host", required=True, help="địa chỉ IP hoặc tên máy của Pi")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--token", default=os.environ.get("PI_API_TOKEN", ""),
                        help="mặc định lấy từ biến môi trường PI_API_TOKEN")
    parser.add_argument("--data-root", type=Path, default=None,
                        help="gốc dữ liệu ArUco của Pi, nếu đọc được từ máy này")
    parser.add_argument("--report", type=Path, default=None, help="ghi báo cáo JSON ra file")
    parser.add_argument("--fixed-ids", action="store_true",
                        help="giữ nguyên camera_session_id trong kịch bản; mặc định thêm hậu tố "
                             "ngẫu nhiên để chạy lại không đụng phiên cũ của Pi")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):   # console cp1252 trên Windows không in được tiếng Việt
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")

    scenarios = []
    for path in args.scenario:
        try:
            scenarios.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            print(f"cannot read scenario {path}: {exc}", file=sys.stderr)
            return 2

    def client_factory(token=None):
        return PiHttpClient(args.host, args.port, args.token if token is None else token)

    environment = Environment(client_factory=client_factory, data_root=args.data_root)
    reports = []
    try:
        for scenario in scenarios:
            if not args.fixed_ids:
                scenario = with_unique_session_ids(scenario)
            report = run_scenario(scenario, environment)
            reports.append(report)
            _print_report(report)
    except ScenarioError as exc:
        print(f"bad scenario: {exc}", file=sys.stderr)
        return 2
    ok = all(report.ok for report in reports)
    if args.report is not None:
        args.report.write_text(json.dumps(
            {"ok": ok, "scenarios": [report.as_dict() for report in reports]}, indent=2),
            encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
