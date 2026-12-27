#!/usr/bin/env python3
"""Run the vendor boot0 of the A733 in an emulator and record its register accesses.

usage: emulate-a733-boot0.py BOOT0-IMAGE

Needs the Python package unicorn. BOOT0-IMAGE is the 32-bit boot0 taken from
sector 16 of the board's card (commit a2322351); it is not part of this
repository. The hardware is modelled by a733_emulation.py.

Environment: OUT = trace file (default trace.txt, PMIC accesses in OUT.pmic),
FORCE = addr=value,... in hex for fixed read values (default: the board ID
voltage of the 8 GB Orange Pi 4 Pro), UNTIL = stop at this UART text,
SECONDS_MAX = stop after this time (default 50),
CARD = image of the start of the SD card; the card driver of this boot0 is then
replaced by reads from the image, and boot0 runs up to the jump to BL31.
"""
import os
import sys

import unicorn
from unicorn import arm_const as arm

from a733_emulation import DRAM, MMIO, SRAM_SIZE, Board, time_limit

BASE, ENTRY = 0x47000, 0x47B00
# Functions of this boot0; the addresses hold only for the image in the docstring
UDELAY, CARD_INIT, CARD_READ, JUMP = 0x48D80, 0x5D398, 0x5B918, 0x48EF0


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)

    uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
    uc.ctl_set_cpu_model(arm.UC_CPU_ARM_MAX)
    uc.mem_map(0, SRAM_SIZE)
    uc.mem_map(DRAM, (1 << 32) - DRAM)
    uc.mem_map(*MMIO)
    with open(sys.argv[1], "rb") as image:
        uc.mem_write(BASE, image.read())
    board = Board(uc, arm.UC_ARM_REG_PC, arm.UC_ARM_REG_LR, os.environ.get("OUT", "trace.txt"))
    board.attach()
    card = open(os.environ["CARD"], "rb") if "CARD" in os.environ else None

    def leave(value):
        uc.reg_write(arm.UC_ARM_REG_R0, value)
        uc.reg_write(arm.UC_ARM_REG_PC, uc.reg_read(arm.UC_ARM_REG_LR))

    def udelay(*_):
        board.note(f"udelay {uc.reg_read(arm.UC_ARM_REG_R0)}")
        leave(0)

    def card_init(*_):
        leave(0)

    def card_read(*_):  # (card, start, count, buffer)
        start, count, buffer = (uc.reg_read(r) for r in (
            arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3))
        card.seek(start * 512)
        uc.mem_write(buffer, card.read(count * 512))
        board.note(f"card read sector {start} count {count} to {buffer:08x}")
        leave(count)

    def jump(*_):
        # boot0 enters BL31 at the address in 0x08001004 (RVBAR), after an RMR reset
        board.stop(f"jump to BL31 at {board.memory(0x08001004, 4):#x}")

    hooks = {UDELAY: udelay}
    if card:
        hooks.update({CARD_INIT: card_init, CARD_READ: card_read, JUMP: jump})
    for address, hook in hooks.items():
        uc.hook_add(unicorn.UC_HOOK_CODE, hook, begin=address, end=address)

    try:
        uc.emu_start(ENTRY, 0xFFFFFFFF, timeout=time_limit(50))
    except unicorn.UcError as e:
        board.why += f" {e}"
    board.finish()


if __name__ == "__main__":
    main()
