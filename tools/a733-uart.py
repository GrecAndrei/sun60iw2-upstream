#!/usr/bin/env python3
"""Console and recorder for the debug UART of the A733 board."""

import argparse
import contextlib
import datetime
import errno
import os
import select
import sys
import termios
import time
import tty
from pathlib import Path

DEVICE = "/dev/serial/by-id/usb-1a86_USB_Single_Serial_5958005183-if00"
LOGS = Path(__file__).resolve().parents[3] / "artifacts/logs/uart"
BAUD_RATES = (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)
QUIT = b"\x1d"  # Ctrl-]
STDIN = 0


class Disconnected(Exception):
    """The USB adapter is not there, or no longer."""


class Log:
    """One file with a line for each event, one with the exact bytes received."""

    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        # mode "x": an existing log is never overwritten
        self.events = path.open("x", encoding="utf-8")
        self.raw = path.with_suffix(".raw").open("xb")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.events.close()
        self.raw.close()

    def event(self, text):
        now = datetime.datetime.now(datetime.timezone.utc)
        self.events.write(f"[{now.isoformat(timespec='milliseconds')}] {text}\n")
        self.events.flush()

    def received(self, data):
        self.event(f"RX {data!r}")
        self.raw.write(data)
        self.raw.flush()

    def sent(self, data):
        # What is typed may be a password, so only its length is kept.
        self.event(f"TX {len(data)} bytes (contents omitted)")


def say(text):
    # The terminal may be in raw mode, where \n does not return the cursor.
    print(text, end="\r\n", file=sys.stderr, flush=True)


@contextlib.contextmanager
def raw_terminal():
    saved = termios.tcgetattr(STDIN)
    tty.setraw(STDIN, termios.TCSANOW)
    try:
        yield
    finally:
        termios.tcsetattr(STDIN, termios.TCSANOW, saved)


@contextlib.contextmanager
def open_port(device, baud, writable):
    """Open the port as 8N1 without any processing or flow control."""
    access = os.O_RDWR if writable else os.O_RDONLY
    try:
        fd = os.open(device, access | os.O_NOCTTY | os.O_NONBLOCK)
    except OSError as error:
        if error.errno in (errno.ENOENT, errno.EIO, errno.ENODEV):
            raise Disconnected(f"cannot open {device}: {error.strerror}") from error
        raise
    try:
        saved = termios.tcgetattr(fd)
        speed = getattr(termios, f"B{baud}")
        # reads return at once; select() says when there is data
        control = list(saved[6])
        control[termios.VMIN] = control[termios.VTIME] = 0
        cflag = termios.CS8 | termios.CREAD | termios.CLOCAL
        termios.tcsetattr(fd, termios.TCSANOW,
                          [0, 0, cflag, 0, speed, speed, control])
        try:
            yield fd
        finally:
            with contextlib.suppress(termios.error):
                termios.tcsetattr(fd, termios.TCSANOW, saved)
    finally:
        os.close(fd)


def receive(port):
    try:
        data = os.read(port, 4096)
    except BlockingIOError:
        return b""
    except OSError as error:
        raise Disconnected("UART adapter disconnected") from error
    if not data:
        raise Disconnected("UART adapter disconnected")
    return data


def send(port, data):
    while data:
        select.select([], [port], [])
        try:
            data = data[os.write(port, data):]
        except BlockingIOError:
            pass
        except OSError as error:
            raise Disconnected("UART adapter disconnected") from error


def seconds_left(deadline):
    return None if deadline is None else max(0, deadline - time.monotonic())


def transfer(port, log, interactive, deadline):
    """Pass data on until the user quits or the time is over."""
    inputs = [port, STDIN] if interactive else [port]
    while True:
        ready, _, _ = select.select(inputs, [], [], seconds_left(deadline))
        if not ready:
            return

        if port in ready:
            data = receive(port)
            log.received(data)
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()

        # text typed before Ctrl-] is still sent; an empty read means stdin closed
        if STDIN in ready:
            typed = os.read(STDIN, 4096)
            data, quit_key, _ = typed.partition(QUIT)
            if data:
                log.sent(data)
                send(port, data)
            if quit_key or not typed:
                return


def wait_for_device(device, interactive, deadline):
    """Return False if the user quits or the time is over first."""
    say(f"Waiting for UART device {device}")
    while seconds_left(deadline) != 0:
        ready, _, _ = select.select([STDIN] if interactive else [], [], [], 0.2)
        if ready:
            typed = os.read(STDIN, 4096)
            if QUIT in typed or not typed:
                return False
        if os.path.exists(device):
            return True
    return False


def log_path(requested, reconnects):
    if not requested:
        now = datetime.datetime.now(datetime.timezone.utc)
        return LOGS / f"a733-uart-{now:%Y%m%dT%H%M%S.%fZ}.log"
    path = Path(requested).expanduser()
    if reconnects:
        return path.with_name(f"{path.stem}.reconnect-{reconnects}{path.suffix}")
    return path


def run(args, interactive):
    deadline = args.duration and time.monotonic() + args.duration
    reconnects = 0
    while True:
        try:
            with open_port(args.device, args.baud, interactive) as port, \
                 Log(log_path(args.log, reconnects)) as log:
                log.event(f"OPEN mode={args.mode} device={args.device} "
                          f"baud={args.baud} format=8N1")
                say(f"UART {args.device} at {args.baud} 8N1, "
                    f"{'interactive' if interactive else 'receive only'}")
                say(f"Log: {log.events.name}, received bytes: {log.raw.name}")
                transfer(port, log, interactive, deadline)
                return
        except Disconnected as error:
            if not args.reconnect:
                raise
            say(str(error))
        if not wait_for_device(args.device, interactive, deadline):
            return
        reconnects += 1


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode, text in (("listen", "record only, never send"),
                       ("console", "interactive console, also recorded")):
        command = modes.add_parser(mode, help=text)
        command.add_argument("--device", default=os.environ.get("A733_UART_DEVICE", DEVICE))
        command.add_argument("--baud", type=int, choices=BAUD_RATES,
                             default=os.environ.get("A733_UART_BAUD", "115200"))
        command.add_argument("--duration", type=float, help="stop after this many seconds")
        command.add_argument("--reconnect", action="store_true",
                             help="wait for the adapter if it is missing or disappears")
        command.add_argument("--log", help=f"log file (default: a new one in {LOGS})")
    args = parser.parse_args()
    if args.duration is not None and args.duration <= 0:
        parser.error("--duration must be positive")
    if args.mode == "console" and not sys.stdin.isatty():
        parser.error("the console needs a terminal")
    return args


def main():
    args = parse_arguments()
    interactive = args.mode == "console"
    if interactive:
        say("Press Ctrl-] to close the console.")
    try:
        with raw_terminal() if interactive else contextlib.nullcontext():
            run(args, interactive)
    except Disconnected as error:
        sys.exit(str(error))
    except PermissionError as error:
        sys.exit(f"{error}\nRun tools/setup-a733-uart-access.sh to get access.")
    except FileExistsError as error:
        sys.exit(f"refusing to overwrite {error.filename}")
    except (OSError, termios.error) as error:
        sys.exit(f"UART session failed: {error}")
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
