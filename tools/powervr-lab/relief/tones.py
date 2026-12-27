#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate tones.rgba: light-major baked tone table for relief shaders.

Layout: 149 light banks (96..244) x 672 entries (256 plain, 256 contour,
160 coast for heights 96..255), each RGBX. Total 400512 bytes.
"""
import argparse
import sys
from pathlib import Path

from atlas import COLORS


def table():
    out = bytearray()
    for light in range(96, 245):
        for slot in range(672):
            h = slot if slot < 256 else (slot - 256 if slot < 512
                                       else slot - 416)
            # Light 192 is flat ground; colour scales by light / 192.
            c = [min(255, b * light // 192) for b in COLORS[h]]
            if slot >= 512:
                c = [(v + 2 * k) // 3 for v, k in zip(c, (253, 232, 175))]
            elif slot >= 256:
                band = h // (16 if h < 96 else 12)
                ink = 2 if band % 4 else 4
                c = [(v * (12 - ink) + k * ink) // 12
                     for v, k in zip(c, (23, 53, 63))]
            out.extend((*c, 255))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path, help="NEW tones.rgba path")
    args = p.parse_args()
    data = table()
    assert len(data) == 400512, len(data)
    try:
        f = args.output.open("xb")
    except OSError as e:
        sys.exit(f"cannot create {args.output}: {e}")
    try:
        with f:
            if f.write(data) != len(data):
                raise OSError("short write")
    except OSError as e:
        args.output.unlink(missing_ok=True)
        sys.exit(f"write failed: {e}")


if __name__ == "__main__":
    main()
