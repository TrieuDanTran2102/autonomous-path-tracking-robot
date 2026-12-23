# Known issues and uncertainties

Verified 2026-12-10, `8ee780f`:

- `config/robot.yaml` has unresolved wheel geometry/encoder fields; `config/camera.yaml` has unresolved calibration files. `scripts/validate_config.py` exits 1 and lists them.
- 2026-12-12: Wheel diameter (nominal 0.065 m), wheelbase (estimated 0.16 m from user's 15–17 cm range), geometric track width (estimated 0.152 m from a 125 mm inner tire gap plus 27 mm tire width), and nominal 90:1 motor gear ratio from the user's product listing were entered in `config/robot.yaml`. Confirm the listed motor matches the installed motor. Encoder PPR remains unresolved; firmware's measured 2142 timer counts per wheel revolution is a different quantity. Camera calibration also remains unresolved.
- 2026-12-12: The seller's IC18091 product listing explicitly says “Encoder: Không có” (no encoder). The firmware's 2142 timer counts/wheel revolution therefore cannot establish a PPR for IC18091; identify the encoder or different motor actually installed on the rear wheels before filling PPR. The earlier ~6 PPR inference assumed an encoder on the motor shaft and is unsupported for this listing.
- Older ESP32 gateway source and `config/network.yaml` still describe the superseded architecture. The visible Raspberry Pi package metadata lists `robot_pi` source and tests, but those files are absent from this workspace; Pi behavior cannot be source-verified.
- `pc_software/src/autonomous_robot_pc/communication/tcp_client.py` and camera localizer raise `NotImplementedError`.
- `stm32_firmware/App/Src/pure_pursuit.c` returns `-1` as a TODO. That tree is separate from active Cube firmware.
- Active Cube build output is `build_usb/` in the current Makefile; recheck it when the build setup changes.
- STM32 board build, USB/DFU, motor safety, Raspberry Pi integration and physical path tracking have not been verified. The Pi-to-STM32 connection is planned as USART3/UART in `robot_motion.h`.

2026-12-12: User observed Windows USB device descriptor failure and CubeProgrammer “No DFU” with BOOT0 measured high, reset pressed and CH340 disconnected. The source of USB electrical/clock failure is unconfirmed. Current firmware console was moved back to USART1 UART but has not been flashed/tested on the board. `make flash` now uses ROM UART with BOOT0 = 1; the USB route remains `make flash-usb` and is unusable on this board until USB is fixed.

2026-12-12: User sent a UART log with continuous encoder telemetry and `[TX]` start commands but no firmware acknowledgement or motion. Polling USART1 one byte per task iteration at 921600 baud could overrun. RX has been changed to circular DMA with a 512-byte buffer; host syntax and firmware build passed, but board-level command acknowledgement and motor response remain unverified.

- The PI speed loop is implemented but not tuned or verified on the board. Its 84% PWM at ~83 RPM feedforward point comes from one forward-running user measurement; reverse and other speeds are uncalibrated, and FL/FR have no encoders. Check real RPM response and stop behavior before using it for turns or autonomous driving.

- The repeating square demo uses timed 84% open-loop forward/rotate phases. No heading or pose sensor closes the route loop; `--turn-ms 1000` is a trial value and the physical 90-degree turn/return to origin are not verified. Validate with wheels raised, then calibrate and supervise on the floor.

- First live square-route attempt on COM13 returned no acknowledgement for start or stop. Serial port opening alone does not prove STM32 communication; treat current motion/stop state as unconfirmed until motor power is visibly off or a stop acknowledgement is received. Updated launcher now probes route status before motion.

- User observed the square route stopping after CH340 removal. Code previously cancelled the route for any unknown UART text and left PA10/RX without a pull-up; both were fixed in source, but causality and board-level outcome remain unverified. If the board or motor driver's supply/common ground depends on CH340, firmware cannot keep it running after unplugging.

- User then observed a route that kept driving straight while UART produced no bytes, despite STM32 power remaining present. A motor-task stack overflow or other task/CPU stall is plausible, not proven. New firmware increases the task stack and cuts PD5 on detected faults or a 500-ms motor-task stall; board-level validation is still required. The SysTick cutoff does not cover a complete loss of MCU clock or motor-driver hardware fault, so retain a physical motor-power cutoff during testing.

- 2026-12-13 PCB design: proposed hardware uses one DRV8833 plus an unverified "TB6615N" instead of the firmware's two DRV8833 modules. The Toshiba TB6612FNG is a possible but unconfirmed part; its STBY/PWM/VCC pins differ. The source's PD5 shutdown and IN1/IN2 drive must be matched to the actual module before PCB routing. The user has not yet supplied an EasyEDA project, pin order, motor stall currents, buck current ratings, source type or ToF module pinout. The repo's pin mapping/BOM still describe older ESP32/three-ToF assumptions.
