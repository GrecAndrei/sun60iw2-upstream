#!/usr/bin/env python3
"""Bounded, explicitly armed watchdog expiry test for the A733 development board."""

import argparse
import array
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

ROOT_UUID = "6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf"
DEVICE = "/dev/watchdog0"
SYSFS = "/sys/class/watchdog/watchdog0"
# Linux include/uapi/linux/watchdog.h; arm64 uses asm-generic ioctl encoding.
WDIOC_SETOPTIONS = 0x80045704
WDIOC_KEEPALIVE = 0x80045705
WDIOC_SETTIMEOUT = 0xC0045706
WDIOS_DISABLECARD = 1


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def read(path):
    return Path(path).read_text().strip()


def preflight():
    if command("findmnt", "-n", "-o", "UUID", "/") != ROOT_UUID:
        raise ValueError("not the authorized A733 root UUID")
    if Path("/boot/a733-ota/pending").exists():
        raise ValueError("trial promotion must finish before the expiry test")
    # systemd feeds the watchdog too (15 s in the trials), which would hide the expiry
    if command("systemctl", "show", "--value", "-p", "RuntimeWatchdogUSec") != "0":
        raise ValueError("systemd runtime watchdog must be disabled for the isolated test")
    if read(SYSFS + "/identity") != "sunxi-wdt":
        raise ValueError("unexpected watchdog identity")
    if read(SYSFS + "/nowayout") != "0":
        raise ValueError("nowayout must be disabled so a failed test can be disarmed")
    if read(SYSFS + "/state") != "inactive":
        raise ValueError("watchdog already active")
    if not stat.S_ISCHR(os.stat(DEVICE).st_mode):
        raise ValueError("watchdog device is not a character device")
    return {"boot_id": read("/proc/sys/kernel/random/boot_id"),
            "release": command("uname", "-r"), "device": DEVICE}


def disarm(fd):
    # Attempt both supported mechanisms, even if the disable ioctl fails.
    try:
        fcntl.ioctl(fd, WDIOC_SETOPTIONS, array.array("i", [WDIOS_DISABLECARD]), True)
    finally:
        try:
            os.write(fd, b"V")
        finally:
            os.close(fd)


def expire(timeout):
    # the hardware watchdog (WDT0) has a 16 s timeout
    if not 1 <= timeout <= 16:
        raise ValueError("timeout must be between 1 and 16 seconds")
    evidence = preflight()
    print(json.dumps({"event": "preflight", **evidence}), flush=True)
    fd = os.open(DEVICE, os.O_WRONLY | os.O_CLOEXEC)
    try:
        interval = array.array("i", [timeout])
        fcntl.ioctl(fd, WDIOC_SETTIMEOUT, interval, True)
        actual = interval[0]
        if not 1 <= actual <= 16:
            raise ValueError(f"unexpected returned timeout: {actual}")
        # Demonstrate feeding before deliberately withholding heartbeats.
        for _ in range(3):
            fcntl.ioctl(fd, WDIOC_KEEPALIVE, array.array("i", [0]), True)
            time.sleep(1)
        fcntl.ioctl(fd, WDIOC_KEEPALIVE, array.array("i", [0]), True)
        print(json.dumps({"event": "A733_WATCHDOG_EXPIRY_ARMED",
                          "timeout_seconds": actual, **evidence}), flush=True)
        # This bounded hardware observation runs inside a managed job. There
        # is no reboot syscall, deliberate kernel hang, or CPU stress here.
        # The reset is due within the timeout; the 8 s is a margin for it.
        time.sleep(actual + 8)
        print("A733_WATCHDOG_EXPIRY_FAILED: still running; disarming", flush=True)
        return 1
    finally:
        disarm(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expire", action="store_true", required=True,
                        help="explicitly authorize the expected hardware reset")
    parser.add_argument("--timeout", type=int, default=16)
    args = parser.parse_args()
    try:
        return expire(args.timeout)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"A733 watchdog test refused/failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
