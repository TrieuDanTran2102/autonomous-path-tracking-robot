"""Build and run the host C tests with gcc -Wall -Wextra -Werror; exit 1 on any failure.

Run from stm32_cube_test: python Test/run_host_tests.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = {
    "motor_control": ["-I", "Test/mocks", "-I", "App/Inc", "App/Src/motor_control.c",
                      "Test/motor_control_open_loop_test.c"],
    "motor_console": ["-I", "Test/mocks", "-I", "App/Inc", "App/Src/motor_control.c",
                      "App/Src/speed_controller.c", "App/Src/motor_console.c",
                      "Test/motor_console_open_loop_test.c"],
    "speed_controller": ["-I", "App/Inc", "App/Src/speed_controller.c",
                         "Test/speed_controller_structure_test.c"],
    "motor_cmd_duty": ["-I", "Test/mocks", "-I", "App/Inc", "App/Src/motor_control.c",
                       "App/Src/speed_controller.c", "App/Src/motor_console.c",
                       "App/Src/rear_speed_watchdog.c", "Test/motor_cmd_duty_test.c"],
    "rear_speed_watchdog": ["-I", "App/Inc", "App/Src/rear_speed_watchdog.c",
                            "Test/rear_speed_watchdog_test.c"],
    "mpu6050": ["-I", "Test/mocks", "-I", "App/Inc", "App/Src/mpu6050.c", "Test/mpu6050_test.c"],
    "imu_telemetry": ["-I", "Test/mocks", "-I", "App/Inc", "App/Src/imu_telemetry.c",
                      "Test/imu_telemetry_test.c"],
}


def main() -> int:
    gcc = shutil.which("gcc")
    if gcc is None:
        print("gcc not found on PATH")
        return 1
    failed = []
    with tempfile.TemporaryDirectory() as folder:
        for name, args in TESTS.items():
            exe = Path(folder) / f"{name}.exe"
            build = subprocess.run([gcc, "-std=c11", "-Wall", "-Wextra", "-Werror", *args,
                                    "-lm", "-o", str(exe)], cwd=ROOT)
            run = subprocess.run([str(exe)], cwd=ROOT) if build.returncode == 0 else None
            if run is None or run.returncode != 0:
                failed.append(name)
    print("FAILED: " + ", ".join(failed) if failed else "all host tests passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
