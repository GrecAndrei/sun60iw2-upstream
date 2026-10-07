#!/usr/bin/env python3
"""A733 debug UART console and capture tool; Python standard library only."""

from __future__ import annotations

import argparse
import datetime as dt
import errno
import os
import select
import sys
import termios
import time
import tty
from pathlib import Path


DEFAULT_DEVICE = (
    "/dev/serial/by-id/usb-1a86_USB_Single_Serial_5958005183-if00"
)
WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
BAUD_RATES = {
    rate: getattr(termios, f"B{rate}")
    for rate in (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)
    if hasattr(termios, f"B{rate}")
}
RECONNECT = 75


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def configure_port(fd: int, baud: int) -> list:
    if baud not in BAUD_RATES:
        supported = ", ".join(str(rate) for rate in BAUD_RATES)
        raise ValueError(f"unsupported baud rate {baud}; supported: {supported}")

    original = termios.tcgetattr(fd)
    attrs = termios.tcgetattr(fd)
    attrs[0] &= ~(
        termios.IGNBRK
        | termios.BRKINT
        | termios.PARMRK
        | termios.ISTRIP
        | termios.INLCR
        | termios.IGNCR
        | termios.ICRNL
        | termios.IXON
        | termios.IXOFF
        | termios.IXANY
        | termios.INPCK
    )
    attrs[1] &= ~termios.OPOST
    attrs[2] &= ~(
        termios.CSIZE
        | termios.PARENB
        | termios.PARODD
        | termios.CSTOPB
        | getattr(termios, "CRTSCTS", 0)
        | getattr(termios, "CMSPAR", 0)
    )
    attrs[2] |= termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[3] &= ~(
        termios.ECHO
        | termios.ECHONL
        | termios.ICANON
        | termios.ISIG
        | termios.IEXTEN
    )
    attrs[4] = BAUD_RATES[baud]
    attrs[5] = BAUD_RATES[baud]
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    return original


def log_paths(log_arg: str | None) -> tuple[Path, Path]:
    if log_arg:
        event_path = Path(log_arg).expanduser()
    else:
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        event_path = WORKSPACE_ROOT / "artifacts/logs/uart" / f"a733-uart-{stamp}.log"
    raw_path = event_path.with_suffix(".raw")
    event_path.parent.mkdir(parents=True, exist_ok=True)
    return event_path, raw_path


def write_rx(data: bytes, event_log, raw_log) -> None:
    event_log.write(f"[{utc_now()}] RX {data!r}\n")
    event_log.flush()
    raw_log.write(data)
    raw_log.flush()
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def write_tx(data: bytes, fd: int, event_log) -> None:
    # Interactive UART input can contain login credentials. Keep the byte count
    # for timing/debugging, but never persist the transmitted contents.
    event_log.write(f"[{utc_now()}] TX {len(data)} bytes (contents omitted)\n")
    event_log.flush()
    view = memoryview(data)
    while view:
        try:
            sent = os.write(fd, view)
        except BlockingIOError:
            select.select([], [fd], [])
            continue
        view = view[sent:]


def wait_for_device(args: argparse.Namespace, deadline: float | None = None) -> bool:
    print(
        f"Waiting for UART device {args.device}; press Ctrl-] to close.",
        file=sys.stderr,
    )
    stdin_attrs = None
    if args.mode == "console" and sys.stdin.isatty():
        stdin_attrs = termios.tcgetattr(sys.stdin.fileno())
        tty.setraw(sys.stdin.fileno(), termios.TCSANOW)

    try:
        while not os.path.exists(args.device):
            if deadline is not None and time.monotonic() >= deadline:
                return False
            if args.mode == "console":
                ready, _, _ = select.select([sys.stdin.fileno()], [], [], 1)
                if ready and b"\x1d" in os.read(sys.stdin.fileno(), 4096):
                    return False
            else:
                time.sleep(1)
        return True
    finally:
        if stdin_attrs is not None:
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, stdin_attrs)


def run(args: argparse.Namespace) -> int:
    readonly = args.mode == "listen"
    flags = (os.O_RDONLY if readonly else os.O_RDWR) | os.O_NOCTTY | os.O_NONBLOCK
    try:
        fd = os.open(args.device, flags)
    except OSError as exc:
        if args.reconnect and exc.errno in (errno.ENOENT, errno.EIO, errno.ENODEV):
            return RECONNECT
        print(f"cannot open {args.device}: {exc}", file=sys.stderr)
        print(
            "Check the adapter path and install access with "
            "tools/setup-a733-uart-access.sh from the A733 project.",
            file=sys.stderr,
        )
        return 1

    original_attrs = None
    stdin_attrs = None
    try:
        original_attrs = configure_port(fd, args.baud)
        event_path, raw_path = log_paths(args.log)
        with event_path.open("x", encoding="utf-8", buffering=1) as event_log, raw_path.open(
            "xb", buffering=0
        ) as raw_log:
            event_log.write(
                f"[{utc_now()}] OPEN mode={args.mode} device={args.device} "
                f"baud={args.baud} format=8N1\n"
            )
            print(
                f"UART {args.device} at {args.baud} 8N1 "
                f"({'receive only' if readonly else 'interactive'}); no startup bytes sent.",
                file=sys.stderr,
            )
            print(f"Text/event log: {event_path}", file=sys.stderr)
            print(f"Exact RX bytes: {raw_path}", file=sys.stderr)
            if not readonly:
                if not sys.stdin.isatty():
                    print("interactive mode requires a terminal", file=sys.stderr)
                    return 2
                stdin_attrs = termios.tcgetattr(sys.stdin.fileno())
                tty.setraw(sys.stdin.fileno(), termios.TCSANOW)
                print("Press Ctrl-] to close the console.", file=sys.stderr)

            start = time.monotonic()
            while True:
                timeout = None
                if args.duration is not None:
                    timeout = max(0.0, args.duration - (time.monotonic() - start))
                    if timeout == 0:
                        break

                readers = [fd]
                if not readonly:
                    readers.append(sys.stdin.fileno())
                ready, _, _ = select.select(readers, [], [], timeout)
                if not ready:
                    break

                if fd in ready:
                    try:
                        received = os.read(fd, 4096)
                    except BlockingIOError:
                        continue
                    except OSError as exc:
                        if exc.errno in (errno.EIO, errno.ENODEV):
                            raise RuntimeError("UART adapter disconnected") from exc
                        raise
                    if not received:
                        raise RuntimeError("UART adapter disconnected")
                    write_rx(received, event_log, raw_log)

                if not readonly and sys.stdin.fileno() in ready:
                    outgoing = os.read(sys.stdin.fileno(), 4096)
                    if not outgoing:
                        break
                    exit_at = outgoing.find(b"\x1d")
                    if exit_at >= 0:
                        if exit_at:
                            write_tx(outgoing[:exit_at], fd, event_log)
                        break
                    write_tx(outgoing, fd, event_log)
    except FileExistsError as exc:
        print(f"refusing to overwrite existing log: {exc.filename}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError, termios.error) as exc:
        if args.reconnect and (
            isinstance(exc, RuntimeError)
            and str(exc) == "UART adapter disconnected"
        ):
            return RECONNECT
        if args.reconnect and isinstance(exc, OSError) and exc.errno in (
            errno.ENOENT,
            errno.EIO,
            errno.ENODEV,
        ):
            return RECONNECT
        print(f"UART session failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if stdin_attrs is not None:
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSANOW, stdin_attrs)
        if original_attrs is not None:
            try:
                termios.tcsetattr(fd, termios.TCSANOW, original_attrs)
            except termios.error:
                pass
        os.close(fd)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="mode", required=True)
    for mode, help_text in (
        ("listen", "capture RX only; this mode never writes to the UART"),
        ("console", "interactive 8N1 console with timestamped event logs"),
    ):
        subparser = subparsers.add_parser(mode, help=help_text)
        subparser.add_argument(
            "--device", default=os.environ.get("A733_UART_DEVICE", DEFAULT_DEVICE)
        )
        subparser.add_argument(
            "--baud", type=int, default=int(os.environ.get("A733_UART_BAUD", "115200"))
        )
        subparser.add_argument(
            "--duration",
            type=float,
            help="stop after this many seconds (useful for bounded capture)",
        )
        subparser.add_argument(
            "--reconnect",
            action="store_true",
            help="wait for the UART adapter and reconnect after it disconnects",
        )
        subparser.add_argument(
            "--log", help="timestamped event log path (default: artifacts/logs/uart)"
        )
        subparser.set_defaults(func=run)
    args = parser.parse_args()
    if args.duration is not None and args.duration <= 0:
        parser.error("--duration must be positive")
    deadline = None if args.duration is None else time.monotonic() + args.duration
    requested_log = args.log
    reconnects = 0
    while True:
        if deadline is not None:
            args.duration = max(0.0, deadline - time.monotonic())
            if args.duration == 0:
                return 0
        status = args.func(args)
        if status != RECONNECT:
            return status
        if not wait_for_device(args, deadline):
            return 0
        reconnects += 1
        if requested_log:
            path = Path(requested_log)
            args.log = str(path.with_name(f"{path.stem}.reconnect-{reconnects}{path.suffix}"))


if __name__ == "__main__":
    raise SystemExit(main())
