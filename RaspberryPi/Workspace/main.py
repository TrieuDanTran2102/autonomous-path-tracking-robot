import time
from status_led import StatusLED

status_led = StatusLED()

def main():
    status_led.start()

    try:
        print("[MAIN] Robot program started")

        while True:
            # Main application
            time.sleep(1)

    finally:
        status_led.stop()
        
        print("[MAIN] Robot program stopped")


if __name__ == "__main__":
    main()