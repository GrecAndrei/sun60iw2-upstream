#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Bake a portable 256x256 scene from an 8-bit PGM; no GPU is used."""
import argparse
import math
import shutil
import struct
import sys
from pathlib import Path

from horizon import bake_horizon
from pack_texture import encode_chain

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "relief"))
from atlas import read_pgm

SIDE = 256
RELIEF_SCALE = 1.22  # Keep in sync with terrain.vert.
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
    if w == SIDE and h == SIDE:
        return bytes(raw)
    xs, ys = taps(w), taps(h)
    cache = {}
    out = bytearray()
    for footprint in ys:
        current = {}
        for j, _ in footprint:
            if j in current:
                continue
            if j in cache:
                current[j] = cache[j]
            else:
                row = raw[j * w:(j + 1) * w]
                current[j] = [sum(row[i] * f for i, f in span)
                              for span in xs]
        out.extend(round(sum(current[j][x] * f for j, f in footprint))
                   for x in range(SIDE))
        cache = current
    return bytes(out)


def smooth(a, b, x):
    t = min(1., max(0., (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def sunlight(heights):
    """Three parallel NW horizon sweeps, in height units above the water plane."""
    horizontal = math.hypot(4, 2.5)
    rise = [horizontal * math.tan(math.radians(a)) / RELIEF_SCALE for a in (20, 23, 26)]
    visibility = [0.] * len(heights)
    for step in rise:
        previous = [0.] * SIDE
        for y in range(SIDE):
            row = [0.] * SIDE
            for x in range(SIDE):
                i = y * SIDE + x
                z = max(0, heights[i] - 96)
                horizon = previous[x - 1] - step if x else -step
                visibility[i] += (1 - smooth(.25, 1.75, horizon - z)) / 3
                row[x] = max(z, horizon)
            previous = row
    return visibility


def mix(a, b, t):
    return tuple(u + (v - u) * t for u, v in zip(a, b))


def material(heights):
    """Bake fixed-sun land radiance or water body color into RGB; A is elevation."""
    data = bytearray()
    exposure = sunlight(heights)
    horizontal = math.hypot(4, 2.5)
    angle = math.radians(23)
    sx, sy, sz = -4 / horizontal * math.cos(angle), math.sin(angle), -2.5 / horizontal * math.cos(angle)
    for y in range(SIDE):
        top, row, bot = max(y - 1, 0) * SIDE, y * SIDE, min(y + 1, SIDE - 1) * SIDE
        for x in range(SIDE):
            i = row + x
            z, vis = heights[i], exposure[i]
            if z < 96:
                c = mix((10, 42, 59), (48, 159, 150), smooth(18, 96, z))
                c = tuple(v * (.55 + .45 * vis) for v in c)
                # Bathymetry and baked shadows have no samples off the map.
                # At open-water edges taper to the analytically shaded ocean.
                margin = min(x, y, SIDE - 1 - x, SIDE - 1 - y)
                c = mix((10, 42, 59), c, smooth(0, 13, margin))
            else:
                west, east = heights[row + max(0, x-1)], heights[row + min(SIDE-1, x+1)]
                north, south = heights[top+x], heights[bot+x]
                dx = (max(96, east) - max(96, west)) * RELIEF_SCALE / 8
                dz = (max(96, south) - max(96, north)) * RELIEF_SCALE / 5
                ny = 1 / math.sqrt(1 + dx*dx + dz*dz)
                direct = max(0., (-dx * sx + sy - dz * sz) * ny) * vis
                exposed = 1 - ny
                c = mix((213, 184, 128), (88, 125, 83), smooth(98, 124, z))
                c = mix(c, (121, 95, 84), smooth(.24, .76, exposed))
                # Pale sediment bands follow elevation, not screen coordinates.
                strata = .5 + .5 * math.sin(z * .73 + x * .12 + y * .061)
                c = mix(c, (179, 141, 109), .32 * strata * exposed)
                snow = smooth(185, 222, z + 13 * ny - 16 * exposed)
                c = mix(c, (235, 229, 210), snow)
                cavity = 1 - .20 * smooth(0, 12, (west + east + north + south) * .25 - z)
                c = tuple(v * (a * cavity + b * direct) for v, a, b in
                          zip(c, (.52, .64, .76), (1.02, .82, .64)))
            data.extend((*[max(0, min(255, round(v))) for v in c], z))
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


def packed_grid(heights):
    """Bake an R8 bilinear sample into each four-byte static vertex."""
    # An original UNORM16 UV addresses texel u16/257. Use eight
    # fractional bits, rounding the signed delta to nearest-even after
    # each axis. Do not assume all GPU samplers round identically.
    axis = [divmod(round(((i * 65535 + 64) // 128) * 256 / 257), 256) for i in range(129)]
    def lerp(a, b, f):
        return a + round((b-a) * f / 256)
    out = bytearray()
    for y, (j, fy) in enumerate(axis):
        top, bot = j * SIDE, min(j+1, SIDE-1) * SIDE
        for x, (i, fx) in enumerate(axis):
            right = min(i+1, SIDE-1)
            t = lerp(heights[top+i], heights[top+right], fx)
            b = lerp(heights[bot+i], heights[bot+right], fx)
            # height * 257 repeats the 8-bit value in both bytes (an R8 pair).
            out.extend(struct.pack("<BBH", x, y, lerp(t, b, fy)*257))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("new_assets", type=Path)
    parser.add_argument("--lean-offshore", action="store_true",
                        help="use cheaper open water beyond the terrain; leave land and near water unchanged")
    parser.add_argument("--compress", choices=("surface", "horizon", "both"),
                        help="encode the selected RGB mip chains; never compress elevation")
    parser.add_argument("--codec", choices=("etc2", "etc1"), default="etc2",
                        help="RGB8 encoder; etc1 is the compatible, lower quality baseline")
    parser.add_argument("--encoder", help="path to host EtcTool (etc2) or etc1tool (etc1)")
    parser.add_argument("--baked-grid", action="store_true",
                        help="store static displacement in the same four-byte vertex record")
    args = parser.parse_args()
    w, h, source = read_pgm(args.input)
    heights = resample(source, w, h)
    surface, horizon = material(heights), bake_horizon()
    compact_surface = args.compress in ("surface", "both")
    compact_horizon = args.compress in ("horizon", "both")
    encoder = args.encoder or ("EtcTool" if args.codec == "etc2" else "etc1tool")
    if compact_surface:
        rgb = bytearray(SIDE**2 * 3)
        for i in range(3):
            rgb[i::3] = surface[i::4]
        surface = encode_chain(bytes(rgb), SIDE, 1, encoder, args.codec)
    if compact_horizon:
        horizon = encode_chain(bytes(horizon), 128, 6, encoder, args.codec)
    out = args.new_assets
    out.mkdir()
    (out / "height.r8").write_bytes(heights)
    (out / ("surface.etc2" if compact_surface else "surface.rgba")).write_bytes(surface)
    (out / ("horizon.etc2" if compact_horizon else "horizon.rgb")).write_bytes(horizon)
    (out / "water-lod.u16").write_bytes(adaptive_indices(heights))
    if args.baked_grid:
        (out / "grid.xyhh").write_bytes(packed_grid(heights))
    common = Path(__file__).with_name("ocean.glsl").read_text()
    for name in SHADERS:
        source = Path(__file__).with_name(name)
        if name.endswith(".frag"):
            text = source.read_text()
            marker = '#include "ocean.glsl"'
            if text.count(marker) != 1:
                raise ValueError(f"{name} must include ocean.glsl once")
            text = text.replace(marker, common)
            if args.lean_offshore and name == "sky.frag":
                version, body = text.split("\n", 1)
                text = version + "\n#define LEAN_OFFSHORE 1\n" + body
            if compact_surface and name == "terrain.frag":
                version, body = text.split("\n", 1)
                text = version + "\n#define SEPARATE_ELEVATION 1\n" + body
            (out / name).write_text(text)
        elif args.baked_grid and name == "terrain.vert":
            version, body = source.read_text().split("\n", 1)
            (out / name).write_text(version + "\n#define BAKED_GRID 1\n" + body)
        else:
            shutil.copyfile(source, out / name)
    print(f"{w}x{h} -> 256x256 height and material maps; {out}")


if __name__ == "__main__":
    main()
