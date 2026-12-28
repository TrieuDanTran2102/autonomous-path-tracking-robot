"""Own Pi components and supervise their start, health, and stop order."""

from __future__ import annotations

import logging
import threading
import time
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from secrets import randbelow
from typing import Protocol

from robot_pi.diagnostics.bench_console import run_bench_console
from robot_pi.api.http_server import PORT, PiHttpServer, heartbeat_online
from robot_pi.mission.mission_store import MissionStore, default_mission_directory
from robot_pi.app.shutdown import (DEFAULT_LOG, ShutdownReport, open_shutdown_log,
                      shutdown_uart, write_shutdown_summary)
from robot_pi.app.paths import MISSION_RUN_LOG_DIR, aruco_data_directory
from robot_pi.ekf.ekf_config import EkfConfig, load_ekf_config
from robot_pi.ekf.ekf_log import EkfRecorder
from robot_pi.ekf.ekf_runner import EkfRunner
from robot_pi.follower.follower_config import FollowerConfig, load_follower_config
from robot_pi.follower.mission_runner import MissionRunner
from robot_pi.follower.run_report import RunArchive
from robot_pi.pose.pose_config import PoseThresholds, load_pose_thresholds
from robot_pi.pose.pose_intake import PoseIntake
from robot_pi.pose.pose_store import PoseStore
from robot_pi.drive.runner import DriveManager
from robot_pi.hardware.status_led import StatusLED
from robot_pi.uart.uart_protocol import UartProtocol


log = logging.getLogger(__name__)
ALIVE_STEP = 0.05


@dataclass(frozen=True)
class ComponentHealth:
    failure: str | None = None
    last_progress_at: float | None = None  # monotonic; component defines its own stall limit


def robot_command(uart, command, runner=None, drive=None):
    if command == "START":
        if runner is None or not runner.enabled:
            return "mission_start_unavailable"
        if drive is None:
            return runner.start()
        return drive.when_idle(runner.start)
    if command == "ARM":
        return "arm_unsupported"
    if command != "STOP":
        return "invalid_command"
    if runner is not None:
        runner.abort("operator_stop")   # before STOP, so the runner cannot queue motion after it
    if uart is None:
        return "uart_unavailable"
    if drive is not None:
        drive.cancel()
    try:
        command_id = uart.request_stop()
    except RuntimeError as exc:
        return str(exc)
    return {"command_id": command_id}


class Component(Protocol):
    """Future thread and process components use the same lifecycle contract."""

    name: str

    def start(self, service: PiService) -> None: ...
    def health(self) -> ComponentHealth: ...
    def stop(self) -> None: ...


class LedComponent:
    name = "led"
    depends_on = ()

    def __init__(self):
        self.led = None

    def start(self, service: PiService) -> None:
        self.led = StatusLED()
        try:
            self.led.start()
        except (OSError, RuntimeError) as exc:
            log.warning("ACT LED unavailable: %s", exc)

    def health(self) -> ComponentHealth:
        return ComponentHealth()  # Indicator failure does not change motor safety.

    def stop(self) -> None:
        if self.led is not None:
            self.led.stop()


class UartComponent:
    name = "uart_task"
    depends_on = ()

    def __init__(self):
        self._stack = ExitStack()
        self.uart = None

    def start(self, service: PiService) -> None:
        try:
            self.uart = self._stack.enter_context(
                UartProtocol("/dev/serial0", initial_sequence=randbelow(255) + 1)
            )
        except OSError as exc:
            log.error("UART unavailable: %s", exc)
            service.report.record_failure("uart_open", str(exc))

    def health(self) -> ComponentHealth:
        return ComponentHealth(self.uart.runtime_failure() if self.uart is not None else None)

    def stop(self) -> None:
        self._stack.close()


class PoseComponent:
    """Holds the vehicle pose the PC sends and records it; independent of motors."""

    name = "pose_intake"
    depends_on = ()
    before = ("http_task",)

    def __init__(self, thresholds: PoseThresholds | None = None, *,
                 flush_interval_s: float = 1.0):
        try:
            data_root = aruco_data_directory()
        except ValueError:
            data_root = None   # a bad data path is a storage fault; it must not stop the Pi
        self.store = PoseStore(data_root)
        # A bad PI_POSE_* value raises ValueError here, before anything is started.
        self.intake = PoseIntake(thresholds=thresholds or load_pose_thresholds(),
                                 recorder=self.store)
        self._flush_interval_s = flush_interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, service: PiService) -> None:
        self._thread = threading.Thread(target=self._housekeeping, name="Pose recorder",
                                        daemon=True)
        self._thread.start()

    def _housekeeping(self) -> None:
        while not self._stop.wait(self._flush_interval_s):
            try:
                self.intake.tick()
                self.store.flush()
            except Exception:  # noqa: BLE001 - recording must never take the Pi down
                log.exception("pose recorder housekeeping failed")

    def health(self) -> ComponentHealth:
        return ComponentHealth()  # A recording fault shows as storage_ok=false, never as a stall.

    def essential_when(self, service: PiService) -> bool:
        return False

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self.intake.close()


class EkfComponent:
    """Runs the Bộ lọc vị trí at 50 Hz; it only reads, and a fault never stops the Pi."""

    name = "ekf"
    depends_on = ("uart_task", "pose_intake")
    before = ("http_task",)

    def __init__(self, config: EkfConfig | None = None):
        # A bad PI_EKF_* value raises ValueError here, before anything is started.
        self._config = config or load_ekf_config()
        self.runner: EkfRunner | None = None
        self.recorder: EkfRecorder | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, service: PiService) -> None:
        uart = service.uart
        try:
            data_root = aruco_data_directory()
        except ValueError:
            data_root = None   # a bad data path only turns recording off
        self.recorder = EkfRecorder(data_root, self._config)
        self.runner = EkfRunner(
            service.pose.intake.samples_since,
            uart.imu_samples_since if uart is not None else (lambda _id: []),
            uart.read_motor_telemetry if uart is not None else (lambda: None),
            config=self._config, recorder=self.recorder,
        )
        self._thread = threading.Thread(target=self.runner.run, args=(self._stop,),
                                        name="EKF", daemon=True)
        self._thread.start()

    def health(self) -> ComponentHealth:
        return ComponentHealth()  # A filter fault must not change motor safety or stop the Pi.

    def essential_when(self, service: PiService) -> bool:
        return False

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        if self.recorder is not None:
            self.recorder.close()


class MissionComponent:
    """Runs one accepted mission after START; idle (and harmless) while disabled."""

    name = "mission_runner"
    depends_on = ("uart_task", "pose_intake", "ekf")
    before = ("http_task",)

    def __init__(self, config: FollowerConfig):
        self.config = config
        self.runner: MissionRunner | None = None

    def start(self, service: PiService) -> None:
        self.runner = MissionRunner(service.uart, service.pose.intake, self.config,
                                    log_dir=MISSION_RUN_LOG_DIR,
                                    estimate=service.ekf.runner.estimate)
        log.info("Path follower %s", f"enabled, pose from {self.config.pose_source}"
                 if self.config.enabled else
                 "disabled (PI_FOLLOWER_ENABLED=0): START is refused")

    def health(self) -> ComponentHealth:
        return ComponentHealth()   # the runner stops the vehicle itself on any fault

    def essential_when(self, service: PiService) -> bool:
        return False

    def stop(self) -> None:
        if self.runner is not None:
            self.runner.close()


class DriveComponent:
    """Timed runs from `drive.py`; the service loop alone keeps the heartbeat alive."""

    name = "drive"
    depends_on = ("uart_task", "mission_runner")
    before = ("http_task",)

    def __init__(self):
        self.manager = None

    def start(self, service: PiService) -> None:
        if service.uart is not None:
            self.manager = DriveManager(service.uart, mission=service.mission.runner)

    def health(self) -> ComponentHealth:
        return ComponentHealth()

    def stop(self) -> None:
        if self.manager is not None:
            self.manager.close()


class HttpComponent:
    name = "http_task"
    depends_on = ("uart_task",)

    def __init__(self):
        self._stack = ExitStack()
        self.server = None
        self.thread = None

    def start(self, service: PiService) -> None:
        uart = service.uart
        age = uart.heartbeat_ack_age_ms if uart is not None else lambda: None
        self.server = self._stack.enter_context(
            PiHttpServer(("0.0.0.0", PORT), service.token, age)
        )
        self.server.mission_store = MissionStore(default_mission_directory())
        runner = service.mission.runner
        self.server.command_backend = lambda command: robot_command(
            uart, command, runner, service.drive)
        self.server.pose_intake = service.pose.intake
        self.server.mission_status = runner.status
        self.server.mission_runs = RunArchive(MISSION_RUN_LOG_DIR)
        self.server.on_mission_accepted = runner.set_mission
        self.server.drive = service.drive
        self.server.read_pose_estimate = service.ekf.runner.read_estimate
        if uart is not None:
            self.server.read_command_result = uart.stop_result
            self.server.read_motor_telemetry = (
                lambda: uart.read_motor_telemetry()
                if heartbeat_online(uart.heartbeat_ack_age_ms()) else None
            )
            self.server.read_imu_telemetry = (
                lambda: uart.read_imu_telemetry()
                if heartbeat_online(uart.heartbeat_ack_age_ms()) else None
            )
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.1}, name="Pi HTTP"
        )
        self.thread.start()
        log.info("Pi HTTP listening on 0.0.0.0:%d", PORT)

    def health(self) -> ComponentHealth:
        if self.thread is not None and not self.thread.is_alive():
            return ComponentHealth("http_server_stopped")
        return ComponentHealth()

    def stop(self) -> None:
        try:
            if self.server is not None and self.thread is not None:
                if self.thread.is_alive():
                    self.server.shutdown()
                self.thread.join(timeout=1.0)
        finally:
            self._stack.close()


class BenchComponent:
    name = "bench_console"
    depends_on = ("uart_task",)

    def __init__(self):
        self.thread = None
        self.stop_event = None

    def start(self, service: PiService) -> None:
        self.stop_event = service.stop_event
        if service.uart is not None:
            self.thread = threading.Thread(
                target=run_bench_console, args=(service.uart, service.stop_event),
                name="Motor bench", daemon=True
            )
            self.thread.start()

    def health(self) -> ComponentHealth:
        return ComponentHealth()  # EOF and quit signal stop_event; stdin may block normally.

    def stop(self) -> None:
        if self.thread is not None:
            self.stop_event.set()
            self.thread.join(timeout=0.2)


class PiService:
    """Composition root; each component owns its resource and health probe."""

    def __init__(self, stop_event: threading.Event, report: ShutdownReport, *,
                 token: str, bench: bool = False, shutdown_log: Path = DEFAULT_LOG,
                 extra_components: tuple[Component, ...] = (),
                 pose_thresholds: PoseThresholds | None = None,
                 follower_config: FollowerConfig | None = None,
                 ekf_config: EkfConfig | None = None):
        self.stop_event = stop_event
        self.report = report
        self.token = token
        self.shutdown_log = shutdown_log
        self._summary_log = None
        self._stopped = False
        self._started = False
        self._uart_component = UartComponent()
        self._pose_component = PoseComponent(pose_thresholds)
        self._ekf_component = EkfComponent(ekf_config)
        self._mission_component = MissionComponent(follower_config or load_follower_config())
        self._drive_component = DriveComponent()
        self._http_component = HttpComponent()
        self._components: list[Component] = [LedComponent(), self._uart_component,
                                             self._pose_component, self._ekf_component,
                                             self._mission_component, self._drive_component,
                                             self._http_component]
        if bench:
            self._components.append(BenchComponent())
        self._components.extend(extra_components)
        self._components = self._order_components(self._components)
        self._active: list[Component] = []
        self._optional_faults: set[str] = set()

    @staticmethod
    def _order_components(components: list[Component]) -> list[Component]:
        """Stable dependency order; `before` lets a producer start ahead of HTTP."""
        by_name = {component.name: component for component in components}
        if len(by_name) != len(components):
            raise ValueError("duplicate_component_name")
        pending = {name: set(getattr(component, "depends_on", ()))
                   for name, component in by_name.items()}
        for component in components:
            for target in getattr(component, "before", ()):
                if target not in pending:
                    raise ValueError(f"unknown_component: {target}")
                pending[target].add(component.name)
        if any(not dependencies <= by_name.keys() for dependencies in pending.values()):
            raise ValueError("unknown_component_dependency")
        ordered = []
        while pending:
            ready = next((component for component in components
                          if component.name in pending and not pending[component.name]), None)
            if ready is None:
                raise ValueError("component_dependency_cycle")
            ordered.append(ready)
            del pending[ready.name]
            for dependencies in pending.values():
                dependencies.discard(ready.name)
        return ordered

    def component(self, name: str) -> Component:
        return next(component for component in self._components if component.name == name)

    @property
    def uart(self):
        return self._uart_component.uart

    @property
    def drive(self) -> DriveManager | None:
        return self._drive_component.manager

    @property
    def pose(self) -> PoseComponent:
        return self._pose_component

    @property
    def mission(self) -> MissionComponent:
        return self._mission_component

    @property
    def ekf(self) -> EkfComponent:
        return self._ekf_component

    def start(self) -> None:
        if self._started or self._stopped:
            raise RuntimeError("service_already_started_or_stopped")
        # Confirm the summary file is writable before opening UART.
        self._summary_log = open_shutdown_log(self.shutdown_log)
        try:
            for component in self._components:
                self._active.append(component)  # Include partially started resources in cleanup.
                component.start(self)
            self._started = True
        except Exception as exc:
            self.report.shutdown_reason = "exception"
            self.report.record_failure("service_start", f"{type(exc).__name__}: {exc}")
            raise

    def wait(self) -> None:
        if not self._started:
            raise RuntimeError("service_not_started")
        try:
            while not self.stop_event.is_set():
                for component in self._active:
                    health = component.health()
                    fault = health.failure
                    if fault is None:
                        self._optional_faults.discard(component.name)
                        continue
                    if health.last_progress_at is not None:
                        age_ms = max(0, int((time.monotonic() - health.last_progress_at) * 1000))
                        fault = f"{fault} last_progress_age_ms={age_ms}"
                    # A component may opt out while idle; missing policy means essential.
                    essential = getattr(component, "essential_when", lambda _service: True)(self)
                    if not essential:
                        if component.name not in self._optional_faults:
                            log.warning("Optional component %s unhealthy: %s", component.name, fault)
                            self._optional_faults.add(component.name)
                        continue
                    self.report.record_failure(component.name, fault)
                    self.report.shutdown_reason = "task_failure"
                    raise RuntimeError(f"{component.name} failed: {fault}")
                if self.uart is not None:
                    self.uart.alive()
                    if not heartbeat_online(self.uart.heartbeat_ack_age_ms()):
                        self.uart.clear_motor_telemetry()
                        self.uart.clear_imu_telemetry()
                self.stop_event.wait(ALIVE_STEP)
        except Exception as exc:
            if self.report.shutdown_reason != "task_failure":
                self.report.shutdown_reason = "exception"
            self.report.record_failure("service_wait", f"{type(exc).__name__}: {exc}")
            raise

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        if self._summary_log is None:
            return
        try:
            shutdown_uart(self.uart, self.report, self._http_component.thread)
        finally:
            for component in reversed(self._active):
                try:
                    component.stop()
                except Exception as exc:
                    self.report.record_failure(f"{component.name}_stop", str(exc))
                    log.exception("Failed to stop %s", component.name)
            write_shutdown_summary(self.report, self.uart, self._summary_log,
                                   self.shutdown_log)
