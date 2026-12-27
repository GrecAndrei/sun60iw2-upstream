#!/usr/bin/env python3
"""Upstream Linux sysfs/RPMsg root API for Orange Pi 4 Pro (Allwinner A733).

Thin Python wrapper strictly over standard upstream Linux kernel ABIs:
  - /sys/class/remoteproc/remoteproc0  (Linux remoteproc)
  - /sys/kernel/debug/remoteproc/...   (Linux remoteproc trace0)
  - /dev/ttyRPMSG0                     (Linux VirtIO rpmsg-tty)
  - /sys/class/leds/green:status       (Linux LED class & triggers)
"""

from __future__ import annotations

import os
from pathlib import Path
import select
import subprocess
import termios
import time


class StatusLed:
    """Control a Linux LED class device via /sys/class/leds/<name>."""

    def __init__(self, name: str = "green:status", root: str = "/sys/class/leds"):
        self.name = name
        self.path = Path(root) / name

    def _read(self, attr: str) -> str:
        return (self.path / attr).read_text(encoding="utf-8").strip()

    def _write(self, attr: str, value: str) -> None:
        (self.path / attr).write_text(f"{value}\n", encoding="utf-8")

    def available_triggers(self) -> tuple[str, list[str]]:
        raw = self._read("trigger").split()
        active = "none"
        triggers: list[str] = []
        for tok in raw:
            if tok.startswith("[") and tok.endswith("]"):
                name = tok[1:-1]
                active = name
                triggers.append(name)
            else:
                triggers.append(tok)
        return active, triggers

    def status(self) -> dict[str, object]:
        active, triggers = self.available_triggers()
        info: dict[str, object] = {
            "led": self.name,
            "path": str(self.path),
            "brightness": int(self._read("brightness")),
            "max_brightness": int(self._read("max_brightness")),
            "trigger": active,
            "available_triggers": triggers,
        }
        for opt in ("delay_on", "delay_off", "invert", "device_name", "link", "tx", "rx"):
            p = self.path / opt
            if p.exists():
                try:
                    info[opt] = self._read(opt)
                except OSError:
                    pass
        return info

    def set_trigger(self, trigger: str) -> None:
        self._write("trigger", trigger)

    def on(self) -> None:
        self.set_trigger("none")
        self._write("brightness", self._read("max_brightness"))

    def off(self) -> None:
        self.set_trigger("none")
        self._write("brightness", "0")

    def heartbeat(self, invert: bool = False) -> None:
        self.set_trigger("heartbeat")
        if (self.path / "invert").exists():
            self._write("invert", "1" if invert else "0")

    def blink(self, delay_on_ms: int = 500, delay_off_ms: int = 500) -> None:
        if delay_on_ms < 0 or delay_off_ms < 0:
            raise ValueError("delays must be non-negative")
        self.set_trigger("timer")
        self._write("delay_on", str(delay_on_ms))
        self._write("delay_off", str(delay_off_ms))

    def oneshot(self, delay_on_ms: int = 100, delay_off_ms: int = 100) -> None:
        self.set_trigger("oneshot")
        self._write("delay_on", str(delay_on_ms))
        self._write("delay_off", str(delay_off_ms))
        self._write("shot", "1")

    def netdev(self, iface: str, link: bool = True, tx: bool = True, rx: bool = True) -> None:
        self.set_trigger("netdev")
        self._write("device_name", iface)
        self._write("link", "1" if link else "0")
        self._write("tx", "1" if tx else "0")
        self._write("rx", "1" if rx else "0")


class RiscvCore:
    """Control the A733 XuanTie E902 core via standard remoteproc and rpmsg-tty."""

    def __init__(
        self,
        rproc: str = "remoteproc0",
        tty: str = "/dev/ttyRPMSG0",
        sysfs_root: str = "/sys/class/remoteproc",
        debugfs_root: str = "/sys/kernel/debug/remoteproc",
    ):
        self.rproc = rproc
        self.tty = Path(tty)
        self.path = Path(sysfs_root) / rproc
        self.debug_path = Path(debugfs_root) / rproc

    def _read(self, attr: str) -> str:
        return (self.path / attr).read_text(encoding="utf-8").strip()

    def _write(self, attr: str, value: str) -> None:
        (self.path / attr).write_text(f"{value}\n", encoding="utf-8")

    @property
    def state(self) -> str:
        return self._read("state")

    @property
    def firmware(self) -> str:
        return self._read("firmware")

    def set_firmware(self, fw_name: str) -> None:
        if self.state != "offline":
            raise RuntimeError("remoteproc must be offline before changing firmware")
        self._write("firmware", fw_name)

    def _ensure_rpmsg_modules(self) -> None:
        # /dev/ttyRPMSG0 comes from rpmsg_tty, so these load before the core starts
        for mod in ("rpmsg_ns", "rpmsg_tty", "rpmsg_char"):
            subprocess.run(
                ["modprobe", mod],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )

    def start(self, fw_name: str | None = None, wait_tty_s: float = 2.0) -> bool:
        self._ensure_rpmsg_modules()
        if fw_name is not None:
            if self.state != "offline":
                self.stop()
            self.set_firmware(fw_name)
        if self.state != "running":
            self._write("state", "start")
        deadline = time.monotonic() + wait_tty_s
        while time.monotonic() < deadline:
            if self.tty.exists():
                return True
            time.sleep(0.02)
        return self.tty.exists()

    def stop(self) -> None:
        if self.state != "offline":
            self._write("state", "stop")

    def restart(self, fw_name: str | None = None, wait_tty_s: float = 2.0) -> bool:
        self.stop()
        return self.start(fw_name=fw_name, wait_tty_s=wait_tty_s)

    def trace(self) -> str:
        trace_file = self.debug_path / "trace0"
        if not trace_file.exists():
            return ""
        return trace_file.read_text(encoding="utf-8", errors="replace")

    def mailbox_irqs(self) -> int:
        try:
            for line in Path("/proc/interrupts").read_text(encoding="utf-8").splitlines():
                if "3004000.mailbox" in line:
                    # adds the per-CPU counts after the colon, up to the name
                    total = 0
                    for tok in line.split(":", 1)[1].split():
                        if not tok.isdigit():
                            break
                        total += int(tok)
                    return total
        except OSError:
            pass
        return 0

    def status(self) -> dict[str, object]:
        return {
            "rproc": self.rproc,
            "name": self._read("name") if (self.path / "name").exists() else None,
            "state": self.state if (self.path / "state").exists() else "unavailable",
            "firmware": self.firmware if (self.path / "firmware").exists() else None,
            "tty": str(self.tty),
            "tty_ready": self.tty.exists(),
            "mailbox_irqs": self.mailbox_irqs(),
        }

    def _open_raw_tty(self) -> int:
        fd = os.open(str(self.tty), os.O_RDWR | os.O_NOCTTY)
        attrs = termios.tcgetattr(fd)
        # no input, output or line processing; VTIME is in tenths of a second
        attrs[0] = 0
        attrs[1] = 0
        attrs[3] = 0
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 1
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        return fd

    def send(self, command: str, timeout_s: float = 2.0) -> tuple[str, float]:
        if not self.tty.exists():
            raise RuntimeError(f"{self.tty} not present (is remoteproc0 running?)")
        fd = self._open_raw_tty()
        try:
            # Drain any stale buffered bytes first.
            while select.select([fd], [], [], 0)[0]:
                if not os.read(fd, 512):
                    break
            t0 = time.monotonic()
            os.write(fd, (command.rstrip("\r\n") + "\n").encode("utf-8"))
            r, _, _ = select.select([fd], [], [], timeout_s)
            if not r:
                raise TimeoutError(f"no reply from E902 within {timeout_s:.1f}s")
            reply = os.read(fd, 512).decode("utf-8", "replace").strip()
            rtt_us = (time.monotonic() - t0) * 1e6
            return reply, rtt_us
        finally:
            os.close(fd)

    def benchmark(self, count: int = 1000, timeout_s: float = 1.0) -> dict[str, float | int]:
        if count <= 0:
            raise ValueError("count must be positive")
        if not self.tty.exists():
            raise RuntimeError(f"{self.tty} not present (is remoteproc0 running?)")
        fd = self._open_raw_tty()
        ok = 0
        min_us = float("inf")
        max_us = 0.0
        try:
            while select.select([fd], [], [], 0)[0]:
                if not os.read(fd, 512):
                    break
            t_start = time.monotonic()
            for _ in range(count):
                t0 = time.monotonic()
                os.write(fd, b"ping\n")
                r, _, _ = select.select([fd], [], [], timeout_s)
                if not r:
                    break
                resp = os.read(fd, 256)
                dt_us = (time.monotonic() - t0) * 1e6
                if resp.startswith(b"pong "):
                    ok += 1
                    min_us = min(min_us, dt_us)
                    max_us = max(max_us, dt_us)
            elapsed = time.monotonic() - t_start
        finally:
            os.close(fd)
        return {
            "sent": count,
            "received": ok,
            "elapsed_ms": round(elapsed * 1000.0, 2),
            "avg_us": round((elapsed * 1e6) / ok, 1) if ok else 0.0,
            "min_us": round(min_us, 1) if ok else 0.0,
            "max_us": round(max_us, 1) if ok else 0.0,
            "msgs_per_sec": round(ok / elapsed, 1) if elapsed > 0 else 0.0,
        }
