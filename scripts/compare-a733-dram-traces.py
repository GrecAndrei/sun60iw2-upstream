#!/usr/bin/env python3
"""Compare the RAM setup of two traces: vendor boot0 and our SPL.

usage: compare-a733-dram-traces.py BOOT0-TRACE SPL-TRACE

Takes the accesses from the DRAM clock setup on and compares, for the clocks,
the RAM controllers and the PHY: the registers written, their final value, the
value at the start of the training, and the order of the sequence registers.
The boot0 trace must be one for a single frequency.
"""
import sys

RANGES = ((0x02002000, 0x02003000), (0x02022000, 0x02025000), (0x03000160, 0x03000170),
          (0x07010250, 0x07010254), (0x0A000000, 0x0AC00000))
# Registers that start or stop something: the order of their values matters
SEQUENCE = {
    "PLL": (0x02002020,), "DRAM clock": (0x02002C00,), "wrapper reset": (0x0A020010,),
    "PHY processor reset": (0x0AAA0132,), "PHY clocks": (0x0AA80100,),
    "DFIMISC 0": (0x0A110510,), "DFIMISC 1": (0x0A510510,), "refresh": (0x0A110208, 0x0A510208),
}
PHY_OWNER = 0x0AAA0000  # 0: the CPU may access the PHY
START = 0x02002588  # the first register of the DRAM clock setup


def load(name):
    writes, on = [], False
    for line in open(name):
        p = line.split()
        if len(p) < 3 or p[0][0] != "W":
            continue
        a, v = int(p[1], 16), int(p[2], 16)
        on = on or a == START
        if on and any(lo <= a < hi for lo, hi in RANGES) and not 0x02002D00 <= a < 0x02002E10:
            writes.append((a, v))
    return writes


def values(writes, until=None):
    """Last value of each register; for the PHY also who owned it then."""
    out, owner = {}, 0
    for a, v in writes:
        if a == until and v == 9:
            break
        if a == PHY_OWNER:
            owner = v
        out[a] = (v, owner) if a >> 20 in (0x0A9, 0x0AA) else (v,)
    return out


def collapse(seq):
    """Drop repeats of a value and of a pair (boot0 repeats some steps per channel)."""
    out = []
    for v in seq:
        if out and out[-1] == v:
            continue
        out.append(v)
        if len(out) > 3 and out[-2:] == out[-4:-2]:
            del out[-2:]
    return out


def show(v):
    if v is None:
        return "not written"
    return f"{v[0]:x}" + (f" (owner {v[1]})" if len(v) > 1 else "")


def main():
    boot0, spl = load(sys.argv[1]), load(sys.argv[2])
    bad = 0
    for title, until in (("when the training starts", 0x0AAA0132), ("at the end", None)):
        x, y = values(boot0, until), values(spl, until)
        diff = [f"  {a:08x} boot0 {show(x.get(a))}, SPL {show(y.get(a))}"
                for a in sorted(set(x) | set(y)) if x.get(a) != y.get(a)]
        print(f"registers {title}: boot0 {len(x)}, SPL {len(y)}, different {len(diff)}")
        print("\n".join(diff[:40]))
        bad += len(diff)
    for title, regs in SEQUENCE.items():
        x, y = ([v for i, (a, v) in enumerate(w) if a in regs] for w in (boot0, spl))
        x, y = collapse(x), collapse(y)
        same = x == y
        bad += not same
        print(f"sequence {title}: {'same' if same else 'DIFFERENT'}")
        if not same:
            print("  boot0", " ".join(f"{v:x}" for v in x), "\n  SPL  ", " ".join(f"{v:x}" for v in y))
    print("RESULT:", "same" if not bad else f"{bad} differences")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
