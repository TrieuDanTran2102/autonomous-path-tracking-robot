"""Host flash workflow checks that do not touch a connected board."""

import unittest
from pathlib import Path
from unittest.mock import patch

import flash_usb


class FlashUsbTests(unittest.TestCase):
    @patch("flash_usb.Path.is_file", return_value=True)
    @patch("flash_usb.subprocess.run")
    @patch("flash_usb.dfu_ready", return_value=True)
    @patch("flash_usb.request_dfu")
    def test_existing_dfu_programs_without_cdc(self, request, ready, run, exists):
        run.return_value.returncode = 0
        self.assertEqual(flash_usb.flash("programmer", Path("firmware.bin"), "USB1", None), 0)
        request.assert_not_called()
        run.assert_called_once_with(
            ["programmer", "-c", "port=USB1", "-w", "firmware.bin",
             "0x08000000", "-v", "-rstbl"], check=False)

    @patch("flash_usb.Path.is_file", return_value=True)
    @patch("flash_usb.time.sleep")
    @patch("flash_usb.subprocess.run")
    @patch("flash_usb.request_dfu")
    @patch("flash_usb.find_robot_usb_port", return_value="COM7")
    @patch("flash_usb.dfu_ready", side_effect=[False, True])
    def test_requests_dfu_before_programming(self, ready, find, request, run, sleep, exists):
        run.return_value.returncode = 0
        self.assertEqual(flash_usb.flash("programmer", Path("firmware.bin"), "USB1", None), 0)
        request.assert_called_once_with("COM7")
        self.assertEqual(ready.call_count, 2)
        run.assert_called_once()

    @patch("flash_usb.Path.is_file", return_value=True)
    @patch("flash_usb.subprocess.run")
    @patch("flash_usb.find_robot_usb_port", side_effect=RuntimeError("CDC missing"))
    @patch("flash_usb.dfu_ready", return_value=False)
    def test_missing_device_never_programs(self, ready, find, run, exists):
        self.assertEqual(flash_usb.flash("programmer", Path("firmware.bin"), "USB1", None), 2)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
