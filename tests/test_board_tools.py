"""Tools for the watchdog, the SDIO clock and the serial port"""

import os
import pty
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT, executable, load


class WatchdogExpiryTests(unittest.TestCase):
    def setUp(self):
        self.helper = load("tools/a733-watchdog-expiry.py")

    def test_wrong_uuid_refused_before_device_access(self):
        with patch.object(self.helper, "command", return_value="wrong-card"), \
             patch.object(self.helper.os, "open") as opened:
            with self.assertRaises(ValueError):
                self.helper.expire(16)
            opened.assert_not_called()

    def test_invalid_timeout_refused_before_preflight(self):
        with patch.object(self.helper, "preflight") as preflight:
            with self.assertRaises(ValueError):
                self.helper.expire(17)
            preflight.assert_not_called()

    def test_systemd_owner_refused(self):
        with patch.object(self.helper, "command", side_effect=[self.helper.ROOT_UUID, "15s"]), \
             patch.object(self.helper.Path, "exists", return_value=False):
            with self.assertRaisesRegex(ValueError, "systemd"):
                self.helper.preflight()

    def test_nowayout_refused(self):
        with patch.object(self.helper, "command", side_effect=[self.helper.ROOT_UUID, "0"]), \
             patch.object(self.helper.Path, "exists", return_value=False), \
             patch.object(self.helper, "read", side_effect=["sunxi-wdt", "1"]):
            with self.assertRaisesRegex(ValueError, "nowayout"):
                self.helper.preflight()

    def test_failed_expiry_is_bounded_and_disarmed(self):
        with patch.object(self.helper, "preflight", return_value={"boot_id": "test"}), \
             patch.object(self.helper.os, "open", return_value=80), \
             patch.object(self.helper.fcntl, "ioctl"), \
             patch.object(self.helper.time, "sleep") as sleep, \
             patch.object(self.helper, "disarm") as disarm:
            self.assertEqual(self.helper.expire(16), 1)
            sleep.assert_called_with(24)
            disarm.assert_called_once_with(80)

    def test_ioctl_failure_also_disarms(self):
        with patch.object(self.helper, "preflight", return_value={}), \
             patch.object(self.helper.os, "open", return_value=80), \
             patch.object(self.helper.fcntl, "ioctl", side_effect=OSError("ioctl failed")), \
             patch.object(self.helper, "disarm") as disarm:
            with self.assertRaises(OSError):
                self.helper.expire(16)
            disarm.assert_called_once_with(80)


class SdioClockTests(unittest.TestCase):
    def run_helper(self, rate=None, register="0x80000000"):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            state = base / "register"
            state.write_text(register)
            ios = base / "ios"
            if rate is not None:
                ios.write_text(f"actual clock:\t{rate} Hz\n")
            devmem = base / "devmem"
            executable(devmem, f'''#!/bin/sh
if [ "$#" = 3 ]; then printf '%s' "$3" > '{state}'; else cat '{state}'; fi
''')
            result = subprocess.run(["sh", str(ROOT / "scripts/a733-sdio-clock.sh")],
                                    env={**os.environ, "DEVMEM": str(devmem),
                                         "A733_SDIO_IOS": str(ios)},
                                    capture_output=True, text=True, timeout=5)
            return result, state.read_text()

    def test_native_clock_does_not_touch_register(self):
        result, register = self.run_helper(rate=46153845, register="0x82000002")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(register, "0x82000002")
        self.assertIn("no register override", result.stdout)

    def test_legacy_known_clock_is_updated(self):
        result, register = self.run_helper(rate=12000000)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(register, "0x81000003")

    def test_unexpected_register_remains_untouched(self):
        result, register = self.run_helper(register="0x82000002")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(register, "0x82000002")

    def test_malformed_rate_does_not_bypass_register_guard(self):
        result, register = self.run_helper(rate="invalid", register="0x82000002")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(register, "0x82000002")


class UartTests(unittest.TestCase):
    def test_receive_only_capture_sends_no_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            master, slave = pty.openpty()
            try:
                log = Path(directory) / "uart.log"
                process = subprocess.Popen(["python3", str(ROOT / "tools/a733-uart.py"),
                    "listen", "--device", os.ttyname(slave), "--duration", "0.4",
                    "--log", str(log)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    # the bytes are sent only once the listener has created its log
                    deadline = time.monotonic() + 3
                    while not log.exists() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    payload = b"boot-test\r\n\x00\xff"
                    os.write(master, payload)
                    stdout, stderr = process.communicate(timeout=4)
                    self.assertEqual(process.returncode, 0, stderr)
                    self.assertEqual(stdout, payload)
                    self.assertEqual(log.with_suffix(".raw").read_bytes(), payload)
                    os.set_blocking(master, False)
                    with self.assertRaises(BlockingIOError):
                        os.read(master, 100)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
            finally:
                os.close(master)
                os.close(slave)

    def test_reconnect_wait_obeys_total_duration(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(["python3", str(ROOT / "tools/a733-uart.py"),
                "listen", "--device", str(Path(directory) / "missing"), "--reconnect",
                "--duration", "0.1"], capture_output=True, timeout=3)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
