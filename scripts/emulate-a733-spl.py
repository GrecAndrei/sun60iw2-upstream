#!/usr/bin/env python3
"""Run our open A733 SPL in an emulator and record its register accesses.

usage: emulate-a733-spl.py U-BOOT-BUILD-DIR [stop-symbol-or-address]

Needs the Python package unicorn and aarch64-linux-gnu-nm. Runs
spl/sunxi-spl.bin at EL3 on the board model of a733_emulation.py, by default
up to board_init_r, which is after the RAM setup. Compare the trace with the one
of the vendor boot0 with compare-a733-dram-traces.py.

Environment: OUT = trace file (default spl-trace.txt), CARD = image that starts
at sector 16 of the SD card (u-boot-sunxi-with-spl.bin); the real card driver runs on
a model of the controller. Use the entry point of BL31 as the stop address.
DUMP = address,size,file (hex) saves memory at the end. UNTIL = stop at this UART
text, SECONDS_MAX = stop after this time (default 50), TYPE = commands for the U-Boot
prompt, separated by semicolons. FAULT = broken RAM: "stuck:address:mask" (bits that
read as 0) or "alias:n" (address line n has no effect), in hex. PMIC = first values
of PMIC registers, PMIC_STUCK = values that never change, both as register=value,...;
PMIC_MISREAD=n = the n-th read is wrong, PMIC_SIDE=a:b:value = a write to a changes b,
PMIC_DEAD=n[:k] = no answer after n writes (until the bus controller is reset more than k times),
PMIC_CUT=n:b = the n-th write breaks off after b bits, PMIC_HOLD=n:k = the data line stays low after n writes until k pulses.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unicorn  # noqa: E402
from unicorn.arm64_const import *  # noqa: E402,F403
from a733_emulation import MMIO, Board, SdCard  # noqa: E402

BASE, DRAM, DRAM_SIZE = 0x47000, 0x40000000, 8 << 30
build = sys.argv[1]
stop = sys.argv[2] if len(sys.argv) > 2 else "board_init_r"
symbols = {}
for line in subprocess.check_output(["aarch64-linux-gnu-nm", build + "/spl/u-boot-spl"], text=True).splitlines():
    addr, _, name = line.split()
    symbols[name] = int(addr, 16)

stop_addr = symbols[stop] if stop in symbols else int(stop, 16)
uc = unicorn.Uc(unicorn.UC_ARCH_ARM64, unicorn.UC_MODE_ARM)
uc.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
uc.mem_map(0, 0x200000)
uc.mem_write(BASE, open(build + "/spl/sunxi-spl.bin", "rb").read())
uc.mem_map(DRAM, DRAM_SIZE)
uc.mem_map(*MMIO)
board = Board(uc, UC_ARM64_REG_PC, UC_ARM64_REG_LR, os.environ.get("OUT", "spl-trace.txt"))
board.attach(unicorn)
# PLL_PERIPH0 as the boot ROM leaves it: 1200, 800 and 480 MHz (from the clock
# rates that Linux shows on the board, not read back from the register)
uc.mem_write(0x020020A0, (0xF8126310).to_bytes(4, "little"))
if "CARD" in os.environ:
    board.card = SdCard(open(os.environ["CARD"], "rb"), 16, board.note)

# Unicorn starts at EL1 whatever PSTATE says. An exception return with PSTATE
# already at EL3h takes it to EL3 for real.
ERET, EL3H = 0x100, 0x3CD
uc.mem_write(ERET, bytes.fromhex("e0039fd6"))
uc.reg_write(UC_ARM64_REG_PSTATE, EL3H)
uc.reg_write(UC_ARM64_REG_CP_REG, (4, 0, 3, 6, 0, EL3H))  # SPSR_EL3
uc.reg_write(UC_ARM64_REG_CP_REG, (4, 0, 3, 6, 1, symbols["_start"]))  # ELR_EL3
uc.reg_write(UC_ARM64_REG_ELR_EL1, symbols["_start"])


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


hooked = [symbols["__udelay"], symbols["hang"], stop_addr]
NOP = 0xD503201F
patched = {}


def replace_missing(cp, replacement):
    """Take out an access to a system register that Unicorn does not have.

    True if this instruction is one and was replaced."""
    gic = cp.crn == 12 and cp.crm >= 8 or (cp.crn, cp.crm) == (4, 6)
    disr = (cp.crn, cp.crm, cp.op2) == (12, 1, 1)
    if cp.op0 != 3 or not (gic or disr or cp.crn == 15):  # 15: specific to a core
        return False
    pc = board.pc
    patched[pc] = patched.get(pc, 0) + 1
    if patched[pc] > 10:
        board.stop(f"cannot replace the instruction at {pc:#x}")
    uc.mem_write(pc, replacement.to_bytes(4, "little"))
    uc.ctl_remove_cache(pc, pc + 4)
    uc.reg_write(UC_ARM64_REG_PC, pc)
    return True


def write_sysreg(_uc, reg, cp, data):
    return replace_missing(cp, NOP)


def read_sysreg(_uc, reg, cp, data):
    """Let the ID registers name the boot core, a Cortex-A55; TF-A looks for it."""
    if replace_missing(cp, 0xD2800000 | instruction_register(board.pc)):  # mov xN, #0
        return True
    ids = {(0, 0): 0x412FD050, (0, 5): 0x81000000}  # MIDR_EL1, MPIDR_EL1
    if (cp.op0, cp.op1, cp.crn) == (3, 0, 0) and (cp.crm, cp.op2) in ids:
        uc.reg_write(reg, ids[cp.crm, cp.op2])
        return True
    return False


def instruction_register(pc):
    return int.from_bytes(uc.mem_read(pc, 4), "little") & 31


uc.hook_add(unicorn.UC_HOOK_INSN, read_sysreg, aux1=UC_ARM64_INS_MRS)
uc.hook_add(unicorn.UC_HOOK_INSN, write_sysreg, aux1=UC_ARM64_INS_MSR)
for a in hooked:
    uc.hook_add(unicorn.UC_HOOK_CODE, code, begin=a, end=a)


def broken_ram(_uc, access, addr, size, value, data):
    kind, where, mask = fault
    if kind == "stuck":
        word = int.from_bytes(uc.mem_read(where, 8), "little")
        uc.mem_write(where, (word & ~mask).to_bytes(8, "little"))
    elif access == unicorn.UC_MEM_WRITE:  # the two halves hold the same data
        uc.mem_write(DRAM + ((addr - DRAM) ^ 1 << where), (value & (1 << 8 * size) - 1).to_bytes(size, "little"))


if "FAULT" in os.environ:
    f = os.environ["FAULT"].split(":")
    fault = f[0], int(f[1], 16), int(f[2], 16) if len(f) > 2 else 0
    first, last = (fault[1], fault[1] + 7) if f[0] == "stuck" else (DRAM, DRAM + DRAM_SIZE - 1)
    uc.hook_add(unicorn.UC_HOOK_MEM_READ | unicorn.UC_HOOK_MEM_WRITE, broken_ram, begin=first, end=last)

try:
    uc.emu_start(ERET, 0xFFFFFFFF, timeout=int(float(os.environ.get("SECONDS_MAX", "50")) * 1e6))
except unicorn.UcError as e:
    board.why += f" {e} at EL{uc.reg_read(UC_ARM64_REG_PSTATE) >> 2 & 3}"
if "DUMP" in os.environ:  # DUMP=address,size,file
    addr, size, name = os.environ["DUMP"].split(",")
    open(name, "wb").write(uc.mem_read(int(addr, 16), int(size, 16)))
board.finish()
