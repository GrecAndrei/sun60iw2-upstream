#!/usr/bin/env python3
"""Run our open A733 SPL in an emulator and record its register accesses.

usage: emulate-a733-spl.py U-BOOT-BUILD-DIR [stop-symbol-or-address]

Runs spl/sunxi-spl.bin at EL3 on the board model of a733_emulation.py, by
default up to board_init_r, which is after the RAM setup. Compare the trace with
the one of the vendor boot0 with compare-a733-dram-traces.py. Needs the Python
package unicorn and aarch64-linux-gnu-nm.

Settings come from the environment. Addresses and register values are in hex.

  OUT=file          trace (default spl-trace.txt), PMIC accesses in file.pmic
  CARD=image        SD card contents from sector 16 on (u-boot-sunxi-with-spl.bin);
                    use the entry point of BL31 as the stop address
  UNTIL=text        stop at this UART text
  SECONDS_MAX=n     stop after this time (default 50)
  TYPE=a;b          commands for the U-Boot prompt
  DUMP=address,size,file
                    save memory at the end

Faults, to see what the SPL does about them:

  FAULT=stuck:address:mask   RAM bits that read as 0
  FAULT=alias:n              RAM address line n has no effect
  PMIC=register=value,...    first values of PMIC registers
  PMIC_STUCK=register=value,...
                             PMIC registers that never change
  PMIC_MISREAD=n             the n-th read is wrong
  PMIC_SIDE=a:b:value        a write to register a changes b
  PMIC_DEAD=n[:k]            no answer after n writes, until the bus controller is
                             reset more than k times
  PMIC_CUT=n:b               the n-th write breaks off after b bits
  PMIC_HOLD=n:k              the data line stays low after n writes until k pulses
"""
import os
import sys

import unicorn
from unicorn import arm64_const as arm64

from a733_emulation import (DRAM, DRAM_SIZE, MMIO, PLL_PERIPH0, SRAM_SIZE, Aarch64, Board, SdCard,
                            read_symbols, time_limit)

BASE = 0x47000


def break_ram(uc, fault):
    """Add the RAM fault "stuck:address:mask" or "alias:n"."""
    kind, *values = fault.split(":")
    values = [int(value, 16) for value in values]

    def stuck(*_):
        address, mask = values
        word = int.from_bytes(uc.mem_read(address, 8), "little")
        uc.mem_write(address, (word & ~mask).to_bytes(8, "little"))

    def alias(_uc, access, addr, size, value, data):
        other = DRAM + ((addr - DRAM) ^ 1 << values[0])  # both halves hold the same data
        uc.mem_write(other, (value & (1 << 8 * size) - 1).to_bytes(size, "little"))

    if kind == "stuck":
        uc.hook_add(unicorn.UC_HOOK_MEM_READ | unicorn.UC_HOOK_MEM_WRITE, stuck,
                    begin=values[0], end=values[0] + 7)
    elif kind == "alias":
        uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, alias, begin=DRAM, end=DRAM + DRAM_SIZE - 1)
    else:
        sys.exit(f"unknown RAM fault {kind}")


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    build = sys.argv[1]
    stop = sys.argv[2] if len(sys.argv) > 2 else "board_init_r"
    symbols = read_symbols(build)

    cpu = Aarch64()
    uc = cpu.uc
    uc.mem_map(0, SRAM_SIZE)
    uc.mem_map(DRAM, DRAM_SIZE)
    uc.mem_map(*MMIO)
    with open(build + "/spl/sunxi-spl.bin", "rb") as image:
        uc.mem_write(BASE, image.read())

    board = Board(uc, arm64.UC_ARM64_REG_PC, arm64.UC_ARM64_REG_LR,
                  os.environ.get("OUT", "spl-trace.txt"))
    board.attach()
    uc.mem_write(PLL_PERIPH0[0], PLL_PERIPH0[1].to_bytes(4, "little"))
    if "CARD" in os.environ:
        board.card = SdCard(open(os.environ["CARD"], "rb"), 16, board.note)
    if "FAULT" in os.environ:
        break_ram(uc, os.environ["FAULT"])

    def udelay(*_):
        board.delay(uc.reg_read(arm64.UC_ARM64_REG_X0))
        cpu.skip_function()

    for address, hook in (
            (symbols["__udelay"], udelay),
            (symbols["hang"], lambda *_: board.stop("hang")),
            (symbols[stop] if stop in symbols else int(stop, 16),
             lambda *_: board.stop("reached " + stop))):
        uc.hook_add(unicorn.UC_HOOK_CODE, hook, begin=address, end=address)

    try:
        cpu.enter_el3(symbols["_start"])
        uc.emu_start(symbols["_start"], 0xFFFFFFFF, timeout=time_limit(50))
    except unicorn.UcError as e:
        board.why += f" {e} at EL{uc.reg_read(arm64.UC_ARM64_REG_PSTATE) >> 2 & 3}"

    if "DUMP" in os.environ:
        address, size, name = os.environ["DUMP"].split(",")
        with open(name, "wb") as dump:
            dump.write(uc.mem_read(int(address, 16), int(size, 16)))
    board.finish()


if __name__ == "__main__":
    main()
