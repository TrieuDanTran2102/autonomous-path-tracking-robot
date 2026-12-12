# Requirements map

Verified 2026-12-10 at `8ee780f` from `../README.md`, `../documents/testing/acceptance_criteria.md` and selected source.

| ID | Requirement intent | Current evidence/status |
|---|---|---|
| R-01 | Four-wheel motion with calibrated direction | Active Cube motor API and `app_init()` observed; hardware unverified |
| R-02 | Encoder feedback and speed control | Active rear encoder/P loop observed; physical accuracy unverified |
| R-03 | PC → Raspberry Pi 4 → STM32 communication | Developer-confirmed target; Pi source absent; protocol and integration unverified |
| R-04 | Camera ArUco pose | PC localizer raises `NotImplementedError` |
| R-05 | Waypoint path tracking | PC path validation exists; separate STM32 Pure Pursuit TODO; integration unverified |
| R-06 | Obstacle/timeout safe stop | Documented requirement; integrated physical behavior unverified |

Use original acceptance criteria for numeric targets and obtain measured hardware evidence before marking any system requirement verified.
