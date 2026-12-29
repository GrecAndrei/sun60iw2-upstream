#!/usr/bin/env python3
"""Run U-Boot proper for the A733 in the emulator, with the SD card and the HDMI output.

usage: emulate-a733-uboot.py <u-boot.bin> [--card IMAGE] [--type TEXT] [--picture PNG]

boot0 and BL31 are left out: U-Boot starts at EL2, as from BL31, with 8 GiB of RAM in its header.
The picture is what the display engine would read from memory. It is only written if the
whole path to the HDMI output is set up. An access to a block that has no clock, reset or
power stops the run, because it freezes the real chip.

--type is sent to the serial port when the countdown starts. "|" waits until the output
has settled, and "\\e", "\\r", "\\t" stand for the usual characters.
Environment: OUT = trace file, UNTIL = UART text that ends the run, SECONDS_MAX.
"""
import argparse
import ctypes
import mmap
import os
import sys
import time
import zlib

import unicorn
from unicorn import arm64_const as arm64

from a733_emulation import (DRAM, DRAM_SIZE, MMIO, PLL_PERIPH0, SRAM_SIZE, UART, Aarch64, Board,
                            SdCard, bit, time_limit)

LOAD_ADDRESS = 0x4A000000
DRAM_SIZE_IN_HEADER = 0x4F8  # MiB, from boot0
EL2H = 0x3C9
SCR_EL3_EL2 = 0x5B1  # EL2 is AArch64 and not secure, HVC allowed
ERET_AT = 0x100

CCU = 0x02002000
PPU, PPU_VO1, PPU_DE = 0x07060000, 10, 1
R_CCU_PPU = 0x070101AC
DE, TCON_TOP, HDMI, TCON = 0x05000000, 0x05510000, 0x05520000, 0x05730000
SYSCON = 0x03000000
EHCI1 = 0x04200000
THS, THS_READINGS = 0x02522000, (2010, 2020, 2000, 1900, 1990)
GPADC, GPADC_READINGS = 0x02521000, (4093, 1373, 1925, 3002, 3710, 2038, 1695, 1649)
R_I2C2, RTC_TIME = 0x07085000, bytes.fromhex("00 00 45 30 12 28 01 12 26")  # 2026-12-28 12:30:45
PSCI_AFFINITY_INFO = 0xC4000004
FIRMWARE_VERSIONS = {0x84000000: 0x10001, 0x80000000: 0x10004}  # PSCI, SMCCC
WRAP = HDMI + 0xE0000

PNG_HEADER = b"\x89PNG\r\n\x1a\n"


class WritableCard(SdCard):
    """The SD card, with writes kept in memory."""

    def __init__(self, image, note):
        super().__init__(image, 0, note)
        self.changed = {}
        self.writing = None  # sector, bytes that are still to come
        self.buffer = bytearray()

    def read_sectors(self, start, count):
        data = bytearray(super().read_sectors(start, count))
        for sector, content in self.changed.items():
            if start <= sector < start + count:
                data[(sector - start) * 512:(sector - start + 1) * 512] = content
        return bytes(data)

    def write(self, reg, value):
        if reg == 0x200 and self.writing is not None:
            self.buffer += value.to_bytes(4, "little")
            while len(self.buffer) >= 512:
                self.changed[self.writing] = bytes(self.buffer[:512])
                self.note(f"card wrote sector {self.writing}")
                del self.buffer[:512]
                self.writing += 1
            return
        super().write(reg, value)

    def command(self, n, arg, has_data):
        app = self.app
        super().command(n, arg, has_data)
        if n in (24, 25) and not app:
            self.rint &= ~bit(8)
            self.writing, self.buffer = arg, bytearray()
            self.resp[0] = 0x900
        elif n in (12, 17, 18):
            self.writing = None


class Display:
    """Checks that each block is on before its registers are used, and finds the picture."""

    def __init__(self, board):
        self.board = board
        self.phy = {}

    def reg(self, addr):
        return self.board.memory(addr, 4)

    def on(self, addr, *bits):
        return all(self.reg(CCU + addr) & bit(b) for b in bits)

    def powered(self, domain):
        return self.reg(PPU + domain * 0x1000) & 15 == 8

    def missing(self, addr):
        """Why an access would freeze the chip, or None"""
        if PPU <= addr < PPU + 0xB000:
            return None if self.reg(R_CCU_PPU) & 1 else "the power controller has no clock"
        if DE <= addr < DE + 0x400000:
            ok = (self.powered(PPU_DE) and self.on(0x5C0, 5) and self.on(0x5E0, 11) and
                  self.on(0xA00, 31) and self.on(0xA04, 0, 16) and self.on(0xA74, 16))
            return None if ok else "the display engine is off"
        if not TCON_TOP <= addr < TCON + 0x1000:
            return None
        if not (self.powered(PPU_VO1) and self.on(0x5C0, 4) and self.on(0x16CC, 0, 16) and
                self.on(0x16EC, 16)):
            return "the video output block is off"
        if TCON <= addr and not self.on(0x1604, 0, 16):
            return "TCON-TV0 is off"
        if HDMI <= addr < HDMI + 0x100000:
            if not self.reg(TCON_TOP + 0x20) & bit(28):
                return "the HDMI gate of the TCON top is closed"
            if not (self.on(0x168C, 0, 16, 17) and self.on(0x1690, 31)):
                return "the HDMI controller is off"
        return None

    def read(self, addr, size, current):
        """Status registers; None for all others"""
        if PPU <= addr < PPU + 0xB000 and addr & 0xFFF == 8:
            return self.reg(addr - 8) & 15
        if addr == WRAP + 0x40:
            pll = self.reg(WRAP + 0x20)
            return 1 if pll & bit(31) and pll & bit(30) and pll & bit(29) else 0
        if addr == HDMI + 0x108:
            return 2  # the write to the PHY is done
        if addr == HDMI + 0x3004:
            conf = self.board.memory(HDMI + 0x3000, 1)
            # hotplug; and lock, if SVSRET and TXPWRON are set and PDDQ is not
            return 0xF2 | (1 if conf & 0x38 == 0x28 else 0)
        if DE <= addr < TCON + 0x1000:
            return current
        return None

    def written(self, addr, value):
        if addr == HDMI + 0x3026 and value == 0x10:
            data = [self.board.memory(HDMI + r, 1) for r in (0x3021, 0x3022, 0x3023)]
            self.phy[data[0]] = data[1] << 8 | data[2]

    def problems(self):
        """What keeps the picture from the screen"""
        r = self.reg
        checks = (
            (self.missing(DE) is None, "display engine off"),
            (self.missing(HDMI) is None, "HDMI off"),
            (self.missing(TCON) is None, "TCON off"),
            (not r(TCON_TOP) & bit(3), "TCON clocked from the clock controller"),
            (r(TCON_TOP + 0x20) & bit(20), "TCON gate closed"),
            (r(TCON + 0x90) & bit(31) and r(TCON) & bit(31), "TCON not running"),
            (r(TCON + 0x40) & 7 == 0, "TCON shows its own pattern"),
            (r(WRAP + 0x20) & bit(27), "PLL output off"),
            (r(DE + 0x8010) & 15 == 4, "display engine not routed to TCON-TV0"),
            (r(DE + 0x1C1000) & 1, "layer off"),
            (r(DE + 0x281000) & bit(8), "blender pipe off"),
            (self.phy == {0x06: 0x0001, 0x10: 0x2080, 0x11: 0x020A, 0x19: 0x0007, 0x0E: 0x8160,
                          0x09: 0x8188}, "PHY settings differ from the tested ones"),
            (r(SYSCON + 0x160) & bit(12), "wrong resistor for the PHY"))
        return [text for good, text in checks if not good]

    def picture(self):
        size = self.reg(DE + 0x1C1004)
        width, height = (size & 0xFFFF) + 1, (size >> 16) + 1
        pitch, start = self.reg(DE + 0x1C100C), self.reg(DE + 0x1C1010)
        return width, height, pitch, bytes(self.board.uc.mem_read(start, pitch * height))


def write_png(path, width, height, pitch, data):
    """XRGB8888, little endian, to PNG"""
    rows = bytearray()
    for y in range(height):
        line = data[y * pitch:y * pitch + width * 4]
        rgb = bytearray(width * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = line[2::4], line[1::4], line[0::4]
        rows += b"\0" + rgb

    def chunk(name, content):
        body = name + content
        return len(content).to_bytes(4, "big") + body + zlib.crc32(body).to_bytes(4, "big")

    head = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes((8, 2, 0, 0, 0))
    with open(path, "wb") as f:
        f.write(PNG_HEADER + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows, 6)) +
                chunk(b"IEND", b""))


class ClockChip:
    """The HYM8563 behind the TWI controller: registers that the bus reads and writes"""
    ADDRESS = 0x51
    DATA, CONTROL, STATUS = 8, 0xC, 0x10

    def __init__(self):
        self.registers = bytearray(RTC_TIME.ljust(16, b"\0"))
        self.data, self.state = 0, 0xF8
        self.expect, self.pointer = "nothing", 0

    def read(self, reg, current):
        if reg == self.CONTROL:
            return current & ~0x30 | 8  # start and stop are over, the interrupt flag is up
        return {self.DATA: self.data, self.STATUS: self.state}.get(reg, current)

    def write(self, reg, value):
        if reg == self.DATA:
            self.data = value & 0xFF
        elif reg == self.CONTROL and value & 0x20:
            self.state, self.expect = (8 if self.expect == "nothing" else 0x10), "address"
        elif reg == self.CONTROL and value & 0x10:
            self.state, self.expect = 0xF8, "nothing"
        elif reg == self.CONTROL and value & 8:  # clears the flag: go on
            self.next_byte(value & 4)

    def next_byte(self, more):
        if self.expect == "address":
            read = self.data & 1
            if self.data >> 1 != self.ADDRESS:
                self.state = 0x48 if read else 0x20
            else:
                self.state, self.expect = (0x40, "read") if read else (0x18, "pointer")
        elif self.expect == "pointer":
            self.pointer, self.state, self.expect = self.data, 0x28, "write"
        elif self.expect == "write":
            self.registers[self.pointer % 16] = self.data
            self.pointer, self.state = self.pointer + 1, 0x28
        elif self.expect == "read":
            self.data = self.registers[self.pointer % 16]
            self.pointer, self.state = self.pointer + 1, 0x50 if more else 0x58


class UbootBoard(Board):
    """The board, with a display, an empty USB port and keys that arrive slowly."""
    QUIET = 1.2  # seconds without output after which the screen has settled

    def __init__(self, uc, trace, keys):
        super().__init__(uc, arm64.UC_ARM64_REG_PC, arm64.UC_ARM64_REG_LR, trace)
        self.until = os.environ.get("UNTIL", "~~").encode()
        self.display = Display(self)
        self.keys = keys
        self.last_output = time.time()
        self.pictures = []
        self.finish_when_quiet = False
        self.at_countdown = bool(keys)
        self.clock_chip = ClockChip()
        uc.hook_add(unicorn.UC_HOOK_INTR, self.firmware_call)

    def next_keys(self):
        """The next group of keys, once the screen has settled"""
        if self.typing:
            return
        if self.at_countdown:  # the first keys belong to the countdown
            if b"stop autoboot" not in self.uart:
                return
            self.at_countdown = False
        elif time.time() - self.last_output < self.QUIET:
            return
        if self.keys:
            self.typing = self.keys.pop(0)
            self.last_output = time.time()
        elif self.finish_when_quiet:
            self.stop("done")

    def print(self, char):
        self.last_output = time.time()
        super().print(char)

    def quiet(self, addr):
        if addr == UART + 0x14:
            self.next_keys()
        return super().quiet(addr)

    def status(self, addr, current):
        why = self.display.missing(addr)
        if why:
            self.stop(f"FROZEN: read of {addr:#x} from pc={self.pc:#x} while {why}")
            return 0
        if EHCI1 <= addr < EHCI1 + 0x100:
            return self.usb(addr - EHCI1, current)
        if THS <= addr < THS + 0x400:
            return self.temperature(addr - THS, current)
        if addr == GPADC + 0x38:
            return 0xFF  # every conversion is done
        if GPADC + 0x80 <= addr < GPADC + 0xA0:
            return GPADC_READINGS[(addr - GPADC - 0x80) // 4]
        if R_I2C2 <= addr < R_I2C2 + 0x20:
            return self.clock_chip.read(addr - R_I2C2, current)
        x = self.display.read(addr, 4, current)
        return x if x is not None else super().status(addr, current)

    def temperature(self, reg, current):
        """Made-up readings around 50 degrees, if the sensors have a clock and are on"""
        if not self.display.on(0xFE4, 0, 16):
            self.stop("FROZEN: the temperature sensors are off")
        if 0xC0 <= reg < 0xD4 and self.memory(THS + 4, 4) >> (reg - 0xC0) // 4 & 1:
            return THS_READINGS[(reg - 0xC0) // 4]
        return current

    def usb(self, reg, current):
        """An EHCI controller with one port and nothing in it"""
        fixed = {0: 0x01000010, 4: 1, 8: 0, 0x14: 0 if self.memory(EHCI1 + 0x10, 4) & 1 else 0x1000}
        if reg == 0x10:
            return current & ~2  # reset is done
        if reg == 0x54:
            return current & bit(12)
        return fixed.get(reg, current)

    def write(self, uc, access, addr, size, value, data):
        why = self.display.missing(addr)
        if why:
            self.stop(f"FROZEN: write to {addr:#x} from pc={self.pc:#x} while {why}")
        super().write(uc, access, addr, size, value, data)
        self.display.written(addr, value & 0xFF)
        if R_I2C2 <= addr < R_I2C2 + 0x20:
            self.clock_chip.write(addr - R_I2C2, value)

    def firmware_call(self, uc, number, data):
        """BL31: only the first core is on"""
        function, core = uc.reg_read(arm64.UC_ARM64_REG_X0), uc.reg_read(arm64.UC_ARM64_REG_X1)
        if function in FIRMWARE_VERSIONS:
            uc.reg_write(arm64.UC_ARM64_REG_X0, FIRMWARE_VERSIONS[function])
        elif function == PSCI_AFFINITY_INFO:
            uc.reg_write(arm64.UC_ARM64_REG_X0, int(core != 0))
        else:
            return self.stop(f"firmware call {function:#x} from pc={self.pc:#x}")
        uc.reg_write(arm64.UC_ARM64_REG_PC, uc.reg_read(arm64.UC_ARM64_REG_PC) + 4)


def shared_memory(size):
    memory = mmap.mmap(-1, size, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS | mmap.MAP_NORESERVE)
    return memory, ctypes.addressof(ctypes.c_char.from_buffer(memory))


def enter_el2(cpu, entry):
    """An exception return from EL3, as BL31 does it"""
    cpu.enter_el3(ERET_AT)
    for register in (((3, 6, 1, 1, 0), SCR_EL3_EL2), ((3, 6, 4, 0, 0), EL2H), ((3, 6, 4, 0, 1), entry)):
        op0, op1, crn, crm, op2 = register[0]
        cpu.uc.reg_write(arm64.UC_ARM64_REG_CP_REG, (crn, crm, op0, op1, op2, register[1]))
    cpu.uc.mem_write(ERET_AT, cpu.ERET.to_bytes(4, "little"))
    cpu.uc.ctl_remove_cache(ERET_AT, ERET_AT + 4)
    cpu.uc.emu_start(ERET_AT, entry, count=1)


def parse_keys(text):
    for name, char in (("\\e", "\x1b"), ("\\r", "\r"), ("\\t", "\t")):
        text = text.replace(name, char)
    return [group.encode() for group in text.split("|")] if text else []


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("uboot")
    parser.add_argument("--card", help="image of the SD card; it is not changed")
    parser.add_argument("--type", default="", metavar="TEXT")
    parser.add_argument("--picture", metavar="PNG")
    parser.add_argument("--serial", metavar="FILE", help="write the raw serial output here")
    parser.add_argument("--changes", metavar="FILE", help="write the changed card sectors here")
    args = parser.parse_args()

    cpu = Aarch64()
    keep = []
    for base, size in ((0, SRAM_SIZE), MMIO, (DRAM, DRAM_SIZE)):
        memory, pointer = shared_memory(size)
        keep.append(memory)
        cpu.uc.mem_map_ptr(base, size, unicorn.UC_PROT_ALL, pointer)

    with open(args.uboot, "rb") as f:
        cpu.uc.mem_write(LOAD_ADDRESS, f.read())
    cpu.uc.mem_write(LOAD_ADDRESS + DRAM_SIZE_IN_HEADER, (8192).to_bytes(4, "little"))
    cpu.uc.mem_write(PLL_PERIPH0[0], PLL_PERIPH0[1].to_bytes(4, "little"))

    board = UbootBoard(cpu.uc, os.environ.get("OUT", "uboot-trace.txt"), parse_keys(args.type))
    board.finish_when_quiet = "UNTIL" not in os.environ
    if args.card:
        board.card = WritableCard(open(args.card, "rb"), board.note)
    board.attach()
    enter_el2(cpu, LOAD_ADDRESS)
    try:
        cpu.uc.emu_start(LOAD_ADDRESS, 0xFFFFFFFFFFFF, timeout=time_limit(60))
    except unicorn.UcError as e:
        board.why = board.why or str(e)

    if args.serial:
        with open(args.serial, "wb") as f:
            f.write(board.uart)
    if args.changes:
        with open(args.changes, "w") as f:
            for sector, content in sorted(board.card.changed.items() if board.card else ()):
                f.write(f"{sector} {content.hex()}\n")
    failed = board.why not in ("done", "until")
    if args.picture and not failed:
        problems = board.display.problems()
        if problems:
            print("--- no picture: " + ", ".join(problems))
            failed = True
        else:
            write_png(args.picture, *board.display.picture())
    board.finish()
    return failed


if __name__ == "__main__":
    sys.exit(main())
