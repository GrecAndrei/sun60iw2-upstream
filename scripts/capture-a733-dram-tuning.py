#!/usr/bin/env python3
"""Turn the memory timings that a boot found into a table for our own SPL.

usage: capture-a733-dram-tuning.py commands > prompt-commands.txt
       capture-a733-dram-tuning.py convert UART-LOG > a733_tuning_orangepi_4_pro.h

"commands" prints U-Boot commands. Type them at the prompt after a boot that ran
the memory training (vendor boot0 or our SPL with the training program). They
only read the PHY, apart from two registers that let the CPU in, which are put
back at the end. "convert" takes the recorded console output and writes the
initialiser for struct dram_tuning in U-Boot. It also checks every other register
that the training writes against the fixed value that our code uses, and stops if
one differs: then the table would not be complete.
"""
import re
import sys

PHY = 0x0A900000
MUX, CLOCKS, DMEM = 0xD0000, 0xC0080, 0x58000
BYTES, LANES, CHANNELS, RANKS = range(4), range(9), range(2), range(2)
# Results in the data memory of the PHY processor (byte offsets). The mode registers
# are stored for channel 0 rank 0, channel 0 rank 1, channel 1 rank 0 and so on.
MODES = {"mr12": 0xB6E, "mr14": 0xB72, "mr15": 0xB76, "mr24": 0xB7A, "mr30": 0xB7E}
FIXED_MODES = {0x5A: "MR1", 0x5E: "MR2", 0x66: "MR10"}
FIXED_VALUES = {"MR1": 0x80, "MR2": 0x88, "MR10": 0x54}
TURNAROUND = 0x26, 0x41  # one list per channel


def byte(n, lane=0):
    return 0x10000 + n * 0x1000 + lane * 0x100


def command(ch, lane=0):
    return 0x30000 + ch * 0x1000 + lane * 0x100


# Written by the training, not by the setup that follows it, and the same in each
# run of the program in the simulator
fixed = {0x2000D: 2, 0x20012: 0x7353, 0x20186: 0x73, 0x70011: 0x10}
for b in BYTES:
    fixed[byte(b)] = 2
    fixed[byte(b) + 0xD9] = 0x9C
    fixed[byte(b) + 0xAA] = 0x800 if b < 2 else 0x1C00
    for ln in LANES:
        fixed[byte(b, ln) + 0xB0] = 4
for c in CHANNELS:
    fixed[command(c) + 0x84] = 1

# (first register, count)
reads = [(DMEM + 0x20 // 2, 0x20), (DMEM + 0x5A // 2, 8), (DMEM + 0xB6E // 2, 10)]
for b in BYTES:
    reads += [(byte(b, ln) + r, n) for ln in LANES for r, n in ((0x10, 4), (0x26, 2), (0x4E, 2))]
    reads += [(byte(b) + r, 2) for r in (0x20, 0x28, 0x2A)]
for c in CHANNELS:
    reads += [(command(c, ln) + 1, 1) for ln in range(10)] + [(command(c) + 2, 1)]
reads += [(r, 1) for r in fixed]


def bus(reg):
    return PHY + reg * 2


def print_commands():
    # MUX and CLOCKS are the two registers that let the CPU in; see the last line
    print(f"md.w {bus(MUX):x} 1; md.w {bus(CLOCKS):x} 1")
    print(f"mw.w {bus(MUX):x} 0; mw.w {bus(CLOCKS):x} 3")
    for reg, count in reads:
        print(f"md.w {bus(reg):x} {count:x}")
    # as phy_get_turnaround() and boot0 leave them
    print(f"mw.w {bus(CLOCKS):x} 0; mw.w {bus(MUX):x} 1")


def convert(name):
    regs = {}
    for line in open(name, errors="replace"):
        m = re.match(r"\s*([0-9a-f]{8}):((?: [0-9a-f]{4})+)", line)
        if m:
            for i, val in enumerate(m[2].split()):
                regs[(int(m[1], 16) - PHY) // 2 + i] = int(val, 16)
    missing = [r + i for r, n in reads for i in range(n) if r + i not in regs]
    if missing:
        sys.exit(f"{len(missing)} registers are not in the log, first {bus(missing[0]):x}")

    def dmem(offset):
        # the data memory is read as 16-bit registers, so a byte is half of one
        return regs[DMEM + offset // 2] >> (offset & 1) * 8 & 0xFF

    wrong = [f"PHY register {r:x} is {regs[r]:x}, expected {v:x}" for r, v in fixed.items() if regs[r] != v]
    wrong += [f"{n} is {dmem(a + i):x}, expected {FIXED_VALUES[n]:x}" for a, n in FIXED_MODES.items()
              for i in range(4) if dmem(a + i) != FIXED_VALUES[n]]
    if wrong:
        sys.exit("\n".join(wrong + ["The table would not describe this training completely."]))

    def turn(*index):
        return max(dmem(first + i) for first in TURNAROUND for i in index)

    def row(vals):
        return "{ " + ", ".join(f"0x{v:03x}" for v in vals) + " }"

    def table(field, rows):
        print(f"\t.{field} = {{")
        for r in rows:
            print(f"\t\t{r},")
        print("\t},")

    def lanes(field, offsets):
        print(f"\t.{field} = {{")
        for b in BYTES:
            print("\t\t{")
            for ln in LANES:
                print("\t\t\t" + row(regs[byte(b, ln) + o] for o in offsets) + ",")
            print("\t\t},")
        print("\t},")

    print("/* SPDX-License-Identifier: GPL-2.0+ */")
    print("/* GENERATED FILE by capture-a733-dram-tuning.py from the results of a memory training */")
    lanes("rx_delay", range(0x10, 0x14))
    lanes("tx_delay", (0x26, 0x27))
    lanes("rx_vref", (0x4E, 0x4F))
    for field, o in (("rx_enable", 0x20), ("dq_offset", 0x28), ("wck_delay", 0x2A)):
        table(field, [row(regs[byte(b) + o + i] for i in RANKS) for b in BYTES])
    print("\t.ca_delay = {")
    for c in CHANNELS:
        vals = [f"0x{regs[command(c, ln) + 1]:03x}" for ln in range(10)]
        print("\t\t{ " + ", ".join(vals[:5]) + ",\n\t\t  " + ", ".join(vals[5:]) + " },")
    print("\t},")
    print("\t.ck_delay = " + row(regs[command(c) + 2] for c in CHANNELS) + ",")
    print("\t.mode = {")
    for c in CHANNELS:
        print("\t\t{")
        for r in RANKS:
            print("\t\t\t{ " + ", ".join(f"0x{dmem(a + c * 2 + r):02x}" for a in MODES.values()) + " },")
        print("\t\t},")
    print("\t},")
    print("\t.turnaround = {")
    print(f"\t\t.rr = {turn(0, 1)}, .ww = {turn(10, 11)},")
    print(f"\t\t.rw_rank = {turn(3, 4)}, .wr_rank = {turn(7, 8)},")
    print(f"\t\t.rw = {turn(2, 5)}, .wr = {turn(6, 9)},")
    print("\t},")


if sys.argv[1:] == ["commands"]:
    print_commands()
elif len(sys.argv) == 3 and sys.argv[1] == "convert":
    convert(sys.argv[2])
else:
    sys.exit(__doc__)
