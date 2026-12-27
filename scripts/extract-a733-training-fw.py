#!/usr/bin/env python3
"""Extract the LPDDR5 training program of the DDR PHY from the vendor boot0.

usage: extract-a733-training-fw.py BOOT0-OR-CARD-IMAGE OUTPUT

The open SPL needs this program for the processor in the DDR PHY. It is
proprietary: keep the output out of the repository and do not publish it.
The input is boot0 itself or an image of the start of the board's card.
"""
import hashlib
import struct
import sys

# the offsets below are only right for the boot0 with this hash
BOOT0_SIZE = 245760
BOOT0_SHA256 = "49bfb4186f13c9642841fd4b7246c6de2d3575341546c877a9d0d6c8b84f4a1c"
# where boot0 keeps the data block and the code of the program
DATA, DATA_START, CODE, CODE_SIZE = 0x277C8, 0x6A, 0x27CFE, 64160
DATA_SIZE = 0x5A0  # data memory 0x400..0x99f
# Data that boot0 writes one by one before the block at DATA
SINGLE = {0x08: 0x0500, 0x24: 0x715D, 0x26: 0x00CE, 0x3A: 4, 0x5A: 4}


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    image = open(sys.argv[1], "rb").read(8192 + BOOT0_SIZE)
    # a card image has boot0 at sector 16, which is 8 KiB in
    for start in (0, 8192):
        boot0 = image[start:start + BOOT0_SIZE]
        if hashlib.sha256(boot0).hexdigest() == BOOT0_SHA256:
            break
    else:
        raise SystemExit("not the known boot0 (commit a2322351); offsets would be wrong")

    data = bytearray(DATA_SIZE)
    for offset, value in SINGLE.items():
        struct.pack_into("<H", data, offset, value)
    data[DATA_START:] = boot0[DATA:CODE]
    out = bytes(data) + boot0[CODE:CODE + CODE_SIZE]
    open(sys.argv[2], "wb").write(out)
    print(f"{sys.argv[2]}: {len(out)} bytes, sha256 {hashlib.sha256(out).hexdigest()}")


if __name__ == "__main__":
    main()
