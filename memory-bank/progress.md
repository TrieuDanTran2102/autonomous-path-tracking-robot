# Progress

2026-12-14, `Agentic_codex`: IMPLEMENTED two-sensor VL53L1X readout in active Cube firmware using I2C1 PB8/PB9 and PD0/PD1 XSHUT, adapted from local `về TOF` sample. Firmware `make` passed with the existing unused `src_name` warning; physical sensor validation remains pending. Obstacle API is informational; no motor stop is connected.

2026-12-10, `feature/motor-driver-encoder` / `8ee780f`:

- OBSERVED: active STM32Cube project and rear-wheel P control API/source exist; physical validation not established.
- OBSERVED: PC CRC and waypoint validation tests pass locally (3 tests); config validator reports unresolved calibration and robot dimensions.
- CORRECTED by developer: Raspberry Pi 4 replaces ESP32 in the target gateway role. Pi source listed in package metadata is absent locally; separate `stm32_firmware` and PC camera/TCP remain skeletons.
- DOCUMENTED: repository instruction, Memory Bank and workflow bootstrap. See [coverage](../docs/reports/documentation-coverage.md).
- NEXT: obtain/review Raspberry Pi source and actual link protocol; replace legacy `config/network.yaml` settings only after confirming the Pi interface, verify STM32 build and physical stop behavior, then test communication before claiming path tracking.

2026-12-12: IMPLEMENTED host GUI UART selection and USART1 console/log firmware fallback for the reported USB Mini failure. `make -C stm32_cube_test` passed with one existing `status.c` warning; encoder GUI parser tests and headless CH340 selection smoke test passed. UART firmware runtime and physical motor behavior remain unverified.

2026-12-12: IMPLEMENTED USART1 circular DMA RX after a user log showed GUI `[TX]` motor commands without any firmware acknowledgement. Firmware build, native host C motor-console test and GUI parser tests passed; actual motor motion remains unverified.

2026-12-12: IMPLEMENTED 84% open-loop default duty for FL/FR/RL/RR in the active firmware, UART GUI and motion display model, based on a user screenshot of all four wheels commanded at 84% with rear encoder speeds near 83 RPM. Firmware build, host console test, Python motion-model tests and offscreen GUI default check passed. This default does not feed the P speed controller; physical repeatability remains unverified.

2026-12-12: IMPLEMENTED PI speed control for the rear-encoder left/right loops. The four-wheel 84% PWM, ~83 RPM measurement is a forward feedforward reference. Kp remains configurable with `p gain`; Ki is configurable with `pi gain`, defaults to 0, and its output is clamped to ±20% PWM with saturation anti-windup. The GUI sends and reads both gains. Firmware build, native controller and console tests, Python parser tests and offscreen GUI smoke passed; board response is not yet verified.

2026-12-12: IMPLEMENTED onboard repeating square route and CH340 UART launcher. Added configurable timed right rotation, route status/stop, read-only GUI queries while a route runs, and motion-model route display updates. Firmware build and host tests passed. The route uses open-loop timing and has no verified heading/position feedback; board-level turn duration and return-to-start accuracy remain unverified.

2026-12-12: IMPLEMENTED square-route unplug resilience: unknown UART bytes no longer cancel route, PA10/RX uses internal pull-up when CH340 is removed, and `route status` reports the last stop cause. Firmware build and host console tests passed. Needs flash and physical unplug test; also verify STM32/driver retain independent power and common ground.

2026-12-12: IMPLEMENTED motor-task fault containment for the observed silent-UART/continuing-PWM failure: stack raised from 512 bytes to 4 KiB, overflow detection enabled, fault/assert handlers disable DRV8833 through PD5, and SysTick disables the driver if the motor task stalls for over 500 ms. Firmware build and ELF size check passed. Native C test could not run because host `gcc`/`clang` is absent. Physical route progression and fault shutdown remain unverified.

2026-12-19 Agentic_codex ? IMPLEMENTED MPU6050 relative yaw, UART measured turns and default gyro-based square corners. Firmware built and mocked console and launcher checks passed. Sensor orientation, bus behavior, settling and floor accuracy await board tests.

2026-12-19 Agentic_codex — Square-route straight legs shortened to 5 seconds for measured and timed turns. Board run pending.
