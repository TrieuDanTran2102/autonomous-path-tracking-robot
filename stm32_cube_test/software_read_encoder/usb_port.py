"""Locate the robot's native USB CDC serial port."""

from serial.tools import list_ports


def is_robot_usb_port(port: object) -> bool:
    description = str(getattr(port, "description", "") or "").upper()
    product = str(getattr(port, "product", "") or "").upper()
    if "STM32 ROBOT ENCODER USB CDC" in (description + " " + product):
        return True
    return getattr(port, "vid", None) == 0x0483 and getattr(port, "pid", None) == 0x5740


def find_robot_usb_port() -> str:
    for port in list_ports.comports():
        if is_robot_usb_port(port):
            return port.device
    raise RuntimeError("STM32 USB CDC port not found; connect USB J4 and run the firmware")
