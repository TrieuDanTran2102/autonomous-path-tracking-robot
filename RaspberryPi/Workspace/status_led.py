
import time
import threading
from pathlib import Path


class StatusLED:
    """
    Raspberry Pi ACT LED status indicator.

    ON:  1 seconds
    OFF: 1 seconds
    Period: 2 seconds
    """

    LED_PATH = Path("/sys/class/leds/ACT")

    def __init__(self, on_time=1, off_time=1):
        self.on_time = on_time
        self.off_time = off_time

        self.trigger_path = self.LED_PATH / "trigger"
        self.brightness_path = self.LED_PATH / "brightness"

        self.stop_event = threading.Event()
        self.thread = None

        self.original_trigger = None

    def _write(self, path, value):
        with open(path, "w") as file:
            file.write(str(value))

    def _set_led(self, state):
        self._write(self.brightness_path, int(state))

    def _blink_task(self):
        while not self.stop_event.is_set():
            self._set_led(True)

            if self.stop_event.wait(self.on_time):
                break

            self._set_led(False)

            if self.stop_event.wait(self.off_time):
                break

    def start(self):
        """Start LED blinking."""

        if self.thread is not None and self.thread.is_alive():
            return

        if not self.LED_PATH.exists():
            raise RuntimeError("ACT LED not found")

        # Save current trigger
        triggers = self.trigger_path.read_text().split()

        self.original_trigger = next(
            (item[1:-1] for item in triggers
             if item.startswith("[") and item.endswith("]")),
            "none"
        )

        # Disable kernel LED trigger
        self._write(self.trigger_path, "none")
        self._set_led(False)

        self.stop_event.clear()

        self.thread = threading.Thread(
            target=self._blink_task,
            name="StatusLED",
            daemon=True
        )

        self.thread.start()

        print("[STATUS LED] Started")

    def stop(self):
        """Stop LED blinking and restore original trigger."""

        if self.thread is None:
            return

        self.stop_event.set()
        self.thread.join()

        self._set_led(False)

        if self.original_trigger:
            self._write(self.trigger_path, self.original_trigger)

        self.thread = None

        print("[STATUS LED] Stopped")
