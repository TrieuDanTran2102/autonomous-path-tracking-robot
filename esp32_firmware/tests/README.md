# ESP32 tests

These are legacy gateway test ideas. The target integration uses Raspberry Pi 4; see `documents/architecture/raspberry_pi_migration.md`.

- Wi-Fi reconnect after access point interruption.
- TCP frame fragmentation/coalescing.
- UART CRC error, malformed length and lost sequence.
- Bidirectional throughput and latency.
- Heartbeat timeout between PC–ESP32 and ESP32–STM32.
- Continuous run for at least 30 minutes without task starvation or memory growth.
