#!/usr/bin/env python3
"""Run our open A733 SPL in an emulator and record its register accesses.

usage: emulate-a733-spl.py U-BOOT-BUILD-DIR [stop-symbol-or-address]

Needs the Python package unicorn, aarch64-linux-gnu-nm and, for CARD, gdb. Runs
spl/sunxi-spl.bin at EL3 on the board model of a733_emulation.py, by default
up to board_init_r, which is after the RAM setup. Compare the trace with the one
of the vendor boot0 with compare-a733-dram-traces.py.

Environment: OUT = trace file (default spl-trace.txt), CARD = image that starts
at sector 16 of the SD card (u-boot-sunxi-with-spl.bin); the card driver is then
replaced by reads from it. Use the entry point of BL31 as the stop address.
DUMP = address,size,file (hex) saves memory at the end.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unicorn  # noqa: E402
from unicorn.arm64_const import *  # noqa: E402,F403
from a733_emulation import MMIO, Board  # noqa: E402

BASE, DRAM, DRAM_SIZE = 0x47000, 0x40000000, 8 << 30
build = sys.argv[1]
stop = sys.argv[2] if len(sys.argv) > 2 else "board_init_r"
symbols = {}
for line in subprocess.check_output(["aarch64-linux-gnu-nm", build + "/spl/u-boot-spl"], text=True).splitlines():
    addr, _, name = line.split()
    symbols[name] = int(addr, 16)

def member(name):
    """Offset of a member of struct mmc, from the debug information."""
    out = subprocess.check_output(["gdb", "-batch", "-ex", f"p/d &((struct mmc *)0)->{name}",
                                   build + "/spl/u-boot-spl"], text=True)
    return int(out.split()[-1])


stop_addr = symbols[stop] if stop in symbols else int(stop, 16)
card = open(os.environ["CARD"], "rb") if "CARD" in os.environ else None
uc = unicorn.Uc(unicorn.UC_ARCH_ARM64, unicorn.UC_MODE_ARM)
uc.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
uc.mem_map(0, 0x200000)
uc.mem_write(BASE, open(build + "/spl/sunxi-spl.bin", "rb").read())
uc.mem_map(DRAM, DRAM_SIZE)
uc.mem_map(*MMIO)
board = Board(uc, UC_ARM64_REG_PC, UC_ARM64_REG_LR, os.environ.get("OUT", "spl-trace.txt"))
board.attach(unicorn)
uc.reg_write(UC_ARM64_REG_PSTATE, 0x3CD)  # EL3h, interrupts masked


def code(_uc, addr, size, data):
    if addr == stop_addr:
        board.stop("reached " + stop)
    elif addr == symbols["hang"]:
        board.stop("hang")
    elif addr == symbols["__udelay"]:
        us = uc.reg_read(UC_ARM64_REG_X0)
        board.us += us
        board.note(f"udelay {us}")
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
    elif addr == symbols.get("mmc_init"):
        for name, value in (("read_bl_len", 512), ("block_dev.blksz", 512), ("block_dev.log2blksz", 9)):
            uc.mem_write(uc.reg_read(UC_ARM64_REG_X0) + members[name], value.to_bytes(4, "little"))
        uc.reg_write(UC_ARM64_REG_X0, 0)
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
    elif addr == symbols.get("mmc_bread"):  # mmc_bread(device, start, count, buffer)
        start, count, buf = (uc.reg_read(r) for r in (UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3))
        card.seek((start - 16) * 512)
        uc.mem_write(buf, card.read(count * 512).ljust(count * 512, b"\0"))
        board.note(f"card read sector {start} count {count} to {buf:08x}")
        uc.reg_write(UC_ARM64_REG_X0, count)
        uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))


hooked = [symbols["__udelay"], symbols["hang"], stop_addr]
if card:
    members = {n: member(n) for n in ("read_bl_len", "block_dev.blksz", "block_dev.log2blksz")}
    hooked += [symbols["mmc_init"], symbols["mmc_bread"]]
for a in hooked:
    uc.hook_add(unicorn.UC_HOOK_CODE, code, begin=a, end=a)
try:
    uc.emu_start(symbols["_start"], 0xFFFFFFFF, timeout=50000000)
except unicorn.UcError as e:
    board.why += f" {e} at EL{uc.reg_read(UC_ARM64_REG_PSTATE) >> 2 & 3}"
if "DUMP" in os.environ:  # DUMP=address,size,file
    addr, size, name = os.environ["DUMP"].split(",")
    open(name, "wb").write(uc.mem_read(int(addr, 16), int(size, 16)))
board.finish()
