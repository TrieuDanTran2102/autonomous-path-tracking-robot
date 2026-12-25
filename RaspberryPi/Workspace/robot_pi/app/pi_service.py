"""Own Pi components and supervise their start, health, and stop order."""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from secrets import randbelow
from typing import Protocol

from robot_pi.diagnostics.bench_console import run_bench_console
from robot_pi.camera.camera_service import CameraConfig, CameraFeed
from robot_pi.camera.capture_archive import CaptureArchive, CaptureError
from robot_pi.vision.aruco_observations import ArucoObservationFeed
from robot_pi.api.http_server import PORT, PiHttpServer, heartbeat_online
from robot_pi.mission.mission_store import MissionStore, default_mission_directory
from robot_pi.app.shutdown import (DEFAULT_LOG, ShutdownReport, open_shutdown_log,
                      shutdown_uart, write_shutdown_summary)
from robot_pi.app.paths import aruco_data_directory
from robot_pi.pose.pose_config import PoseThresholds, load_pose_thresholds
from robot_pi.pose.pose_intake import PoseIntake
from robot_pi.pose.pose_store import PoseStore
from robot_pi.hardware.status_led import StatusLED
from robot_pi.uart.uart_protocol import UartProtocol


log = logging.getLogger(__name__)
ALIVE_STEP = 0.05


@dataclass(frozen=True)
class ComponentHealth:
    failure: str | None = None
    last_progress_at: float | None = None  # monotonic; component defines its own stall limit


def robot_command(uart, command):
    if command == "START":
        return "mission_start_unavailable"
    if command == "ARM":
        return "arm_unsupported"
    if command != "STOP":
        return "invalid_command"
    if uart is None:
        return "uart_unavailable"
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


CAMERA_ENABLED_ENV = "PI_CAMERA_ENABLED"
_TRUE = frozenset(("1", "true", "yes", "on"))
_FALSE = frozenset(("", "0", "false", "no", "off"))


def camera_enabled_from_env() -> tuple[bool, str | None]:
    """The Pi camera path is off unless `PI_CAMERA_ENABLED=1`; a bad value keeps it off."""
    raw = os.environ.get(CAMERA_ENABLED_ENV)
    if raw is None:
        return False, None
    value = raw.strip().lower()
    if value in _TRUE:
        return True, None
    if value in _FALSE:
        return False, None
    return False, f"{CAMERA_ENABLED_ENV} must be 0 or 1, got {raw!r}"


class CameraComponent:
    """The Pi's own camera (legacy path): off by default now that the PC owns the camera.

    The code stays; with the flag off no `CameraFeed` or `ArucoObservationFeed` is created."""

    name = "camera_task"
    depends_on = ()
    before = ("http_task",)

    def __init__(self, feed: CameraFeed | None = None):
        self.feed = feed
        self.enabled = feed is not None   # an injected feed is an explicit opt-in
        self.session_id = uuid.uuid4().hex
        self.aruco: ArucoObservationFeed | None = None
        self.archive: CaptureArchive | None = None
        self._config_error: str | None = None

    def start(self, service: PiService) -> None:
        if self.feed is None:
            enabled, flag_error = camera_enabled_from_env()
            if flag_error is not None:
                self._config_error = flag_error
                log.warning("Pi camera stays disabled: %s", flag_error)
                return
            if not enabled:
                log.info("Pi camera disabled (set %s=1 to enable it)", CAMERA_ENABLED_ENV)
                return
            self.enabled = True
            try:
                self.feed = CameraFeed(CameraConfig.from_env())
            except ValueError as exc:
                self._config_error = str(exc)
                log.warning("Camera configuration invalid: %s", exc)
                return
        self.feed.start()
        try:
            self.archive = CaptureArchive(self.feed, self.session_id, aruco_data_directory())
        except ValueError as exc:
            log.warning("Capture storage unavailable: %s", exc)
        pose_recorder = None
        intrinsics_file = os.environ.get("PI_ARUCO_POSE_INTRINSICS")
        marker_map_file = os.environ.get("PI_ARUCO_MARKER_MAP")
        if intrinsics_file and marker_map_file and self.archive is not None:
            from robot_pi.vision.aruco_pose_log import ArucoPoseRecorder

            pose_recorder = ArucoPoseRecorder(
                root=self.archive.data_root, camera_config=self.feed.config,
                session_id=self.session_id,
                intrinsics_path=Path(intrinsics_file).expanduser(),
                marker_map_path=Path(marker_map_file).expanduser())
        elif intrinsics_file or marker_map_file:
            log.warning("Live ArUco pose requires both PI_ARUCO_POSE_INTRINSICS and PI_ARUCO_MARKER_MAP")
        self.aruco = ArucoObservationFeed(self.feed, session_id=self.session_id,
                                          pose_recorder=pose_recorder)
        self.aruco.start()

    def health(self) -> ComponentHealth:
        failure = self._config_error or (self.feed.failure() if self.feed else None)
        return ComponentHealth(failure)

    def essential_when(self, service: PiService) -> bool:
        return False

    def status(self) -> dict:
        if not self.enabled:
            return {"online": False, "enabled": False}
        status = self.feed.status() if self.feed else {
            "online": False, "frame_id": None, "frame_age_ms": None,
        }
        raw = self.feed.latest_raw() if self.feed else None
        if raw is not None:
            height, width = raw.image.shape[:2]
        else:
            width = height = None
        config = self.feed.config if self.feed else None
        return {**status, "camera_session_id": self.session_id,
                "frame_width_px": width, "frame_height_px": height,
                "camera_mode": None if config is None else {
                    "device": str(config.device), "width_px": config.width_px,
                    "height_px": config.height_px, "fps": config.fps}}

    def latest(self):
        return self.feed.latest() if self.feed else None

    def aruco_latest(self) -> dict:
        if self.aruco is not None:
            return self.aruco.latest()
        return {
            "status": "WAITING_FOR_SCAN", "camera_session_id": self.session_id,
            "frame_id": None, "capture_time_ms": None, "age_ms": None,
            "dictionary": "DICT_4X4_50", "frame_width_px": None,
            "frame_height_px": None, "observations": [],
        }

    def capture(self, payload: object) -> dict:
        if self.archive is None:
            raise CaptureError("capture_storage_failed", 500)
        return self.archive.capture(payload)

    def read_captured_image(self, session_id: str, capture_id: str) -> bytes:
        if self.archive is None:
            raise CaptureError("capture_storage_failed", 500)
        return self.archive.read_image(session_id, capture_id)

    def stop(self) -> None:
        if self.aruco is not None:
            self.aruco.stop()
        if self.feed is not None:
            self.feed.stop()


class PoseComponent:
    """Holds the vehicle pose the PC sends and records it; independent of camera and motors."""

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


class HttpComponent:
    name = "http_task"
    depends_on = ("uart_task", "camera_task")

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
        self.server.command_backend = lambda command: robot_command(uart, command)
        self.server.pose_intake = service.pose.intake
        self.server.camera_enabled = service.camera.enabled
        self.server.camera_status = service.camera.status
        self.server.read_camera_frame = service.camera.latest
        self.server.read_aruco_observations = service.camera.aruco_latest
        self.server.capture_image = service.camera.capture
        self.server.read_captured_image = service.camera.read_captured_image
        if uart is not None:
            self.server.read_command_result = uart.stop_result
            self.server.read_motor_telemetry = (
                lambda: uart.read_motor_telemetry()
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
                 pose_thresholds: PoseThresholds | None = None):
        self.stop_event = stop_event
        self.report = report
        self.token = token
        self.shutdown_log = shutdown_log
        self._summary_log = None
        self._stopped = False
        self._started = False
        self._uart_component = UartComponent()
        self._camera_component = CameraComponent()
        self._pose_component = PoseComponent(pose_thresholds)
        self._http_component = HttpComponent()
        self._components: list[Component] = [LedComponent(), self._uart_component,
                                             self._camera_component, self._pose_component,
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
    def camera(self) -> CameraComponent:
        return self._camera_component

    @property
    def pose(self) -> PoseComponent:
        return self._pose_component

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
