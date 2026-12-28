#!/usr/bin/env python3
"""Read what has to be known before our boot code or PCIe runs on the board.

usage, from the laptop, with the board booted normally:
    ssh a733 python3 - < scripts/check-a733-board.py

It only reads. On the PMIC's I2C bus it sends the number of a register and reads
one byte; no register is written. It reads the SPI flash through the read-only
device and the GPIO list from debugfs. Each result is OK, STOP (do not go on
with what it names) or a plain note. The exit status is 1 if anything says STOP.
"""
import ctypes
import fcntl
import glob
import os
import sys

PMIC_ADDR, I2C_RDWR, I2C_M_RD = 0x36, 0x0707, 0x0001
CARD_UUID = "6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf"

# name, voltage register, its mask, expected bits, enable register, its bit, mV,
# what needs it
EXACT = (
    ("DCDC2", 0x13, 0x7F, 0x1E, 0x10, 1, 800, "open boot code"),
    ("DCDC6", 0x17, 0x7F, 0x06, 0x10, 5, 560, "open boot code"),
    ("DCDC7", 0x18, 0x7F, 0x3A, 0x10, 6, 1080, "open boot code"),
    ("ELDO1", 0x3A, 0x3F, 0x17, 0x22, 6, 1075, "open boot code"),
)
# supplies that may be off; if on, only this value is right
IF_ON = (
    ("DCDC1", 0x12, 0x1F, 0x17, 0x10, 0, 3300, "PCIe"),
    ("BLDO1", 0x2A, 0x1F, 0x0D, 0x20, 6, 1800, "PCIe"),
    ("CLDO5", 0x33, 0x1F, 0x0D, 0x21, 7, 1800, "PCIe"),
)
# left as the PMIC has them; the most their users allow, in mV (10 mV steps from 500)
AT_MOST = (("DCDC3", 0x14, 1050), ("DCDC4", 0x15, 960), ("DCDC5", 0x16, 1050))


def judge_pmic(regs):
    """regs: register number -> value. Returns (level, text) pairs."""
    out = []

    def line(ok, text):
        out.append(("OK" if ok else "STOP", text))

    line(regs[0x0E] == 0x03, f"PMIC chip ID {regs[0x0E]:02x} (03 expected)")
    line(regs[0xFF] == 0x00, f"PMIC register page {regs[0xFF]:02x} (00 expected)")
    if any(level == "STOP" for level, _ in out):
        out.append(("STOP", "the registers below cannot be trusted"))
    for name, reg, mask, want, en, bit, mv, user in EXACT:
        on = bool(regs[en] >> bit & 1)
        line(on and regs[reg] & mask == want,
             f"{name} register {reg:02x} = {regs[reg]:02x}, {'on' if on else 'off'}: "
             f"expected {want:02x} in the low bits and on ({mv} mV, {user})")
    for name, reg, mask, want, en, bit, mv, user in IF_ON:
        on = bool(regs[en] >> bit & 1)
        line(not on or regs[reg] & mask == want,
             f"{name} register {reg:02x} = {regs[reg]:02x}, {'on' if on else 'off'}: "
             + (f"expected {want:02x} ({mv} mV, {user})" if on else f"off, so its value does not matter yet ({user})"))
    for name, reg, most in AT_MOST:
        n = regs[reg] & 0x7F
        # above step 70 the steps are 20 mV
        mv = 500 + 10 * n if n <= 70 else 1200 + 20 * (n - 70)
        line(mv <= most, f"{name} register {reg:02x} = {regs[reg]:02x}: {mv} mV, at most {most} allowed")
    return out


def judge_flash(data):
    """data: the whole SPI flash. Returns (level, text) pairs."""
    used = len(data) - data.count(0xFF)
    # eGON.BT0 is 4 bytes into a 512-byte block; TOC0.GLH is at its start
    found = [hex(at) for at in range(0, len(data), 512)
             if data[at + 4:at + 12] == b"eGON.BT0" or data[at:at + 8] == b"TOC0.GLH"]
    out = [("note", f"SPI flash: {len(data) >> 20} MiB, {used} bytes are not ff")]
    if found:
        out.append(("STOP", f"SPI flash holds what looks like a boot loader at {', '.join(found[:5])}: "
                            "the board may start it instead of USB recovery"))
    else:
        out.append(("OK", "SPI flash has no eGON or TOC0 header: it should not keep the board from USB recovery"))
    return out


def slot_power(listing):
    """listing: /sys/kernel/debug/gpio. What it says about PL3, pin 3 of the r_pio controller."""
    ours = False
    for line in listing.splitlines():
        if line.startswith("gpiochip"):
            ours = "7025000" in line
        elif ours and line.split()[:1] == ["gpio-3"]:
            return line.strip()
    return "not claimed by any driver, so its state is not listed"


def read_byte(fd, reg):
    class Msg(ctypes.Structure):
        _fields_ = [("addr", ctypes.c_uint16), ("flags", ctypes.c_uint16),
                    ("len", ctypes.c_uint16), ("buf", ctypes.c_void_p)]

    class Data(ctypes.Structure):
        _fields_ = [("msgs", ctypes.POINTER(Msg)), ("nmsgs", ctypes.c_uint32)]

    out, back = ctypes.c_uint8(reg), ctypes.c_uint8(0)
    msgs = (Msg * 2)(Msg(PMIC_ADDR, 0, 1, ctypes.addressof(out)),
                     Msg(PMIC_ADDR, I2C_M_RD, 1, ctypes.addressof(back)))
    fcntl.ioctl(fd, I2C_RDWR, Data(msgs, 2))
    return back.value


def read_pmic():
    found = glob.glob("/sys/bus/i2c/devices/*-0036")
    if len(found) != 1:
        raise OSError(f"expected one device at address 0x36, found {found}")
    bus = os.path.basename(found[0]).split("-")[0]
    wanted = sorted({0x0E, 0xFF, *range(0x10, 0x40)})
    fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)
    try:
        regs, changed = {}, []
        for reg in wanted:
            # each register is read twice; one that changes is reported as STOP
            regs[reg], again = read_byte(fd, reg), read_byte(fd, reg)
            if again != regs[reg]:
                changed.append(f"{reg:02x}: {regs[reg]:02x} then {again:02x}")
        return bus, regs, changed
    finally:
        os.close(fd)


def root_uuid():
    """UUID of the card behind /boot; the system itself may be on the NVMe drive"""
    device = os.stat("/boot").st_dev
    for link in glob.glob("/dev/disk/by-uuid/*"):
        if os.stat(link).st_rdev == device:
            return os.path.basename(link)
    return None


def main():
    out = []
    out.append(("note", f"kernel {os.uname().release}"))
    root = root_uuid()
    out.append(("OK" if root == CARD_UUID else "STOP",
                "booted from the expected card" if root == CARD_UUID else f"unexpected card behind /boot: {root}"))
    try:
        bus, regs, changed = read_pmic()
        out.append(("note", f"PMIC on I2C bus {bus}"))
        if changed:
            out.append(("STOP", "registers that read differently the second time: " + ", ".join(changed)))
        out += judge_pmic(regs)
        print("PMIC 10-3f: " + " ".join(f"{regs[r]:02x}" for r in range(0x10, 0x40)))
    except (OSError, KeyError) as e:
        out.append(("STOP", f"PMIC not read: {e}"))
    try:
        with open("/dev/mtd0ro", "rb") as flash:
            out += judge_flash(flash.read())
    except OSError as e:
        out.append(("STOP", f"SPI flash not read: {e}"))
    try:
        with open("/sys/kernel/debug/gpio") as listing:
            out.append(("note", "PL3 (M.2 slot power): " + slot_power(listing.read())))
    except OSError as e:
        out.append(("note", f"GPIO list not read: {e}"))
    for level, text in out:
        print(f"{level:4}  {text}")
    sys.exit(any(level == "STOP" for level, _ in out))


if __name__ == "__main__":
    main()
