# Data flow

Updated 2026-12-10 at `8ee780f`. The developer-confirmed target flow uses Raspberry Pi 4 in place of the ESP32 gateway. The older `../documents/interfaces/communication_protocol.md` is a proposed frame reference; its Pi compatibility is not verified.

```mermaid
sequenceDiagram
  participant PC
  participant PI as Raspberry Pi 4
  participant STM as STM32
  participant MOTOR as Motor driver
  PC-->>PI: planned pose / waypoint / command over Wi-Fi
  PI-->>STM: planned validated USART3 / UART command
  STM->>MOTOR: active Cube PWM / direction logic
  STM-->>PI: planned telemetry / fault
  PI-->>PC: planned network telemetry
```

The older protocol document proposes SOF `0xA5`, version/type, 16-bit sequence/length, payload and CRC-16/MODBUS, with a 256-byte payload cap and little-endian fields. `pc_software/communication/protocol.py` implements message constants and CRC only. The Raspberry Pi implementation and interoperability are not available for source review here. Active local motor control flows from Cube `app_step()` through encoder feedback, P controller and motor console to motor control. Sensor and heartbeat fail-safe behavior is a requirement, not a verified system result.
