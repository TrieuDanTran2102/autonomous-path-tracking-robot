import itertools
import logging
import signal
import sys
import time
import os

from status_led import StatusLED
from uart_protocol import Command, UartProtocol

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
                    
status_led = StatusLED()

UART_LOOP_TEST = True # True: gửi lặp vô hạn các lệnh bên dưới để quan sát (Hercules...). False: chạy chương trình chính
SEND_PERIOD = 5  # giây giữa hai lệnh
STOP_ALIVE_TEST = False  # True: không gọi alive() để kiểm chứng heartbeat biến mất
ALIVE_STEP = 0.05        # giây, bước ngủ nhỏ để vẫn gọi alive() đều


# (lệnh, data) gửi lần lượt rồi quay lại từ đầu
UART_TEST_CMDS = (
    (Command.IDLE, 0),        # lệnh vô hại
    (Command.START, 0),
    (Command.STOP, 0),
)

def _sleep_alive(uart: UartProtocol, seconds: float) -> None:
    """Ngủ theo bước nhỏ, gọi alive() giữa các bước (giả lập vòng chính còn chạy)."""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        if not STOP_ALIVE_TEST:
            uart.alive()
        time.sleep(min(ALIVE_STEP, left))


def uart_loop_test(uart: UartProtocol) -> None:
    """Gửi lặp vô hạn các lệnh test; ACK từ STM32 được log bởi handler mặc định."""
    for cmd, data in itertools.cycle(UART_TEST_CMDS):
        if not STOP_ALIVE_TEST:
            uart.alive()                 # để lệnh vừa gửi được tính là bằng chứng sống
        seq = uart.send(cmd, data)
        if seq:
            print(f"[MAIN] sent {cmd.name} data={data} seq={seq}")
        else:
            print(f"[MAIN] send {cmd.name} failed")
        _sleep_alive(uart, SEND_PERIOD)


def main():
    status_led.start()

    try:
        print("[MAIN] Robot program started")

        with UartProtocol("/dev/serial0") as uart:
            try:
                if UART_LOOP_TEST:
                    uart_loop_test(uart)  # không bao giờ return

                while True:
                    # Main application
                    _sleep_alive(uart, 1)
            finally:
                uart.send(Command.STOP)  # dừng robot khi thoát chương trình

    finally:
        status_led.stop()

        print("[MAIN] Robot program stopped")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # systemctl stop -> chạy finally
    main()