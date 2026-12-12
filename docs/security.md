# Security and safety

Verified 2026-12-10 at `8ee780f`; evidence `../config/README.md`, `../documents/interfaces/communication_protocol.md`, `../stm32_cube_test/App/Inc/robot_motion.h`.

Network/serial input must validate length, type, sequence, CRC and payload ranges before actuating. Commands need explicit arming and timely pose/heartbeat; faults and STOP must dominate motion. These are design requirements, not verified integrated enforcement. Keep Wi-Fi secrets in local/non-versioned config; avoid copying values from `RaspberryPi/config.local.yaml` or logs into documentation. Review memory lifetime, queue bounds, UART DMA/interrupt race conditions and safe motor outputs in firmware changes. Hardware pin/power changes require review against `../hardware/wiring/pin_mapping.csv` and power budget. Do not claim a security review of uninspected modules.
