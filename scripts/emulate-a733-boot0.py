#!/usr/bin/env python3
"""Run the vendor boot0 of the A733 in an emulator and record its register accesses.

usage: emulate-a733-boot0.py BOOT0-IMAGE [seconds]

Needs the Python package unicorn. BOOT0-IMAGE is the 32-bit boot0 taken from
sector 16 of the board's card (commit a2322351); it is not part of this
repository. The hardware is modelled by a733_emulation.py.

Environment: OUT = trace file (default trace.txt, PMIC accesses in OUT.pmic),
FORCE = addr=value,... in hex for fixed read values (default: the board ID
voltage of the 8 GB Orange Pi 4 Pro), UNTIL = stop at this UART text,
CARD = image of the start of the SD card; the card driver of this boot0 is then
replaced by reads from the image, and boot0 runs up to the jump to BL31.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unicorn  # noqa: E402
from unicorn.arm_const import *  # noqa: E402,F403
from a733_emulation import MMIO, Board  # noqa: E402

BASE, ENTRY = 0x47000, 0x47B00
UDELAY, CARD_INIT, CARD_READ, JUMP = 0x48D80, 0x5D398, 0x5B918, 0x48EF0

uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
uc.ctl_set_cpu_model(UC_CPU_ARM_MAX)
uc.mem_map(0, 0x200000)
uc.mem_write(BASE, open(sys.argv[1], "rb").read())
uc.mem_map(0x40000000, 0xC0000000)  # DRAM
uc.mem_map(*MMIO)
board = Board(uc, UC_ARM_REG_PC, UC_ARM_REG_LR, os.environ.get("OUT", "trace.txt"))
board.attach(unicorn)
card = open(os.environ["CARD"], "rb") if "CARD" in os.environ else None


def leave(value):
    uc.reg_write(UC_ARM_REG_R0, value)
    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))


def code(_uc, addr, size, data):
    if addr == UDELAY:
        board.note(f"udelay {uc.reg_read(UC_ARM_REG_R0)}")
        leave(0)
    elif addr == CARD_INIT:
        leave(0)
    elif addr == CARD_READ:  # read(card, start, count, buffer)
        start, count, buf = (uc.reg_read(r) for r in (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
        card.seek(start * 512)
        uc.mem_write(buf, card.read(count * 512))
        board.note(f"card read sector {start} count {count} to {buf:08x}")
        leave(count)
    elif addr == JUMP:
        board.stop("jump to BL31 at %#x" % int.from_bytes(uc.mem_read(0x08001004, 4), "little"))


for a in (UDELAY, CARD_INIT, CARD_READ, JUMP) if card else (UDELAY,):
    uc.hook_add(unicorn.UC_HOOK_CODE, code, begin=a, end=a)
try:
    uc.emu_start(ENTRY, 0xFFFFFFFF, timeout=int(float(sys.argv[2]) * 1e6) if len(sys.argv) > 2 else 50000000)
except unicorn.UcError as e:
    board.why += f" {e}"
board.finish()
