#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Bake a portable 256x256 scene from an 8-bit PGM; no GPU is used."""
import argparse
import math
import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "relief"))
from atlas import read_pgm

SIDE = 256
SHADERS = ("terrain.vert", "terrain.frag", "sky.vert", "sky.frag")


def taps(n):
    """Box-area footprint for minification, bilinear center for magnification."""
    rows = []
    for i in range(SIDE):
        if n >= SIDE:
            a, b = i * n, (i + 1) * n
            rows.append([(j, (min(b, (j + 1) * SIDE) - max(a, j * SIDE)) / n)
                         for j in range(a // SIDE, (b + SIDE - 1) // SIDE)])
        else:
            q = max(0., min(n - 1., (i + .5) * n / SIDE - .5))
            j = int(q)
            rows.append([(j, 1 - (q - j)), (min(j + 1, n - 1), q - j)])
    return rows


def resample(raw, w, h):
    xs, ys = taps(w), taps(h)
    tmp = []
    for y in range(h):
        row = raw[y * w:(y + 1) * w]
        tmp.append([sum(row[j] * f for j, f in weights) for weights in xs])
    return bytes(round(sum(tmp[j][x] * f for j, f in weights))
                 for weights in ys for x in range(SIDE))


def smooth(a, b, x):
    t = min(1., max(0., (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def material(heights):
    """Tangent-free world normals (X,Z), soft ambient occlusion, raw height."""
    data = bytearray()
    def sample(x, y):
        return heights[max(0, min(SIDE - 1, y)) * SIDE + max(0, min(SIDE - 1, x))]

    # World extents and vertical scale match terrain.vert. Use land normals
    # only above tide level; the water shader supplies its own micro-normal.
    for y in range(SIDE):
        for x in range(SIDE):
            z = sample(x, y)
            dx = (max(96, sample(x + 1, y)) - max(96, sample(x - 1, y))) * 1.65 / 8
            dz = (max(96, sample(x, y + 1)) - max(96, sample(x, y - 1))) * 1.65 / 5
            inv = 1 / math.sqrt(1 + dx * dx + dz * dz)
            valley = sum(max(0, sample(x + sx, y + sy) - z) for sx, sy in
                         ((-4, 0), (4, 0), (0, 4), (0, -4))) / 4
            ao = 1 - smooth(0, 35, valley) * .38
            data.extend((round(127.5 * (1 - dx * inv)), round(127.5 * (1 - dz * inv)),
                         round(255 * ao), z))
    return data


def adaptive_indices(heights):
    # Keep the original triangulation anywhere that could be above sea level.
    # Classify the whole texture footprint (including bilinear filter support),
    # not just corners. Preserve every outer vertex of each flat 8x8 patch:
    # neighboring detailed meshes then share edges without T-junctions.
    out = bytearray()
    def tri(a, b, c):
        out.extend(struct.pack("<3H", a, b, c))
    def v(x, y):
        return y * 129 + x
    for y in range(0, 128, 8):
        for x in range(0, 128, 8):
            lo, hi = max(0, x * 2 - 2), min(256, 2 * (x + 8) + 2)
            flat = all(max(heights[j * 256 + lo:j * 256 + hi]) <= 96
                       for j in range(max(0, 2 * y - 2), min(256, 2 * (y + 8) + 2)))
            if flat:
                edge = ([v(x, y + i) for i in range(8)] +
                        [v(x + i, y + 8) for i in range(8)] +
                        [v(x + 8, y + 8 - i) for i in range(8)] +
                        [v(x + 8 - i, y) for i in range(8)])
                for i, a in enumerate(edge):
                    tri(a, edge[(i + 1) % len(edge)], v(x + 4, y + 4))
            else:
                for j in range(y, y + 8):
                    for i in range(x, x + 8):
                        a = v(i, j)
                        tri(a, a + 129, a + 1)
                        tri(a + 1, a + 129, a + 130)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("new_assets", type=Path)
    args = parser.parse_args()
    w, h, source = read_pgm(args.input)
    heights = resample(source, w, h)
    out = args.new_assets
    out.mkdir()
    (out / "height.r8").write_bytes(heights)
    (out / "surface.rgba").write_bytes(material(heights))
    (out / "water-lod.u16").write_bytes(adaptive_indices(heights))
    for name in SHADERS:
        shutil.copyfile(Path(__file__).with_name(name), out / name)
    print(f"{w}x{h} -> 256x256 height and material maps; {out}")


if __name__ == "__main__":
    main()
