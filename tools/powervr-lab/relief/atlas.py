#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Render an 8-bit PGM as a relief map; check Vulkan readback before export."""
import argparse
import math
import os
import re
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

MAX_SIDE = 4096
HEADER_LIMIT = 4096
WS = b" \t\r\n\v\f"
# Colour stops by height: sea below 96, land from 96 up.
SEA = [(0, (8, 32, 55)), (56, (19, 78, 103)), (95, (98, 178, 176))]
LAND = [(96, (232, 213, 161)), (134, (157, 186, 140)), (166, (72, 138, 122)),
        (192, (124, 127, 120)), (221, (204, 159, 120)), (255, (251, 242, 216))]


def dimensions(w, h, limit=MAX_SIDE):
    if not (1 <= w <= limit and 1 <= h <= limit):
        raise ValueError(f"expected dimensions in 1..{limit}, got {w}x{h}")
    return w, h


def read_pgm(path):
    # P5 uses a single separator after maxval. Raster bytes may themselves
    # be newlines, spaces or '#'; do not tokenize or strip any of them.
    with path.open("rb") as f:
        raw = f.read(HEADER_LIMIT + MAX_SIDE ** 2 + 1)
    header = raw[:HEADER_LIMIT]
    fields, pos = [], 0
    for _ in range(4):
        while pos < len(header):
            if header[pos] in WS:
                pos += 1
            elif header[pos] == ord("#"):
                end = header.find(b"\n", pos)
                if end < 0:
                    raise ValueError("unterminated PGM comment")
                pos = end + 1
            else:
                break
        m = re.match(rb"[^#\s]+", header[pos:])
        if not m:
            raise ValueError("incomplete PGM header")
        fields.append(m[0])
        pos += len(m[0])
    if fields[0] != b"P5" or fields[3] != b"255" or not all(v.isdigit() for v in fields[1:3]):
        raise ValueError("expected one binary PGM (P5), 8-bit maxval 255")
    w, h = dimensions(int(fields[1]), int(fields[2]))
    if pos >= len(header) or header[pos] not in WS:
        raise ValueError("missing PGM raster separator")
    pos += 1
    # Some writers use CRLF for the separator; only consume LF if the
    # promised raster length disambiguates it from the first height.
    if header[pos - 1:pos + 1] == b"\r\n" and len(raw) == pos + 1 + w * h:
        pos += 1
    if len(raw) != pos + w * h:
        raise ValueError("PGM raster length differs from its dimensions")
    return w, h, raw[pos:]


def write_netpbm(path, kind, w, h, raster):
    with path.open("xb") as f:
        try:
            f.write(f"{kind}\n{w} {h}\n255\n".encode("ascii"))
            f.write(raster)
            f.flush()
        except OSError:
            path.unlink(missing_ok=True)
            raise


def palette(z):
    stops = SEA if z < 96 else LAND
    for (low, a), (high, b) in zip(stops, stops[1:]):
        if z <= high:
            return tuple((x * (high - z) + y * (z - low)) // (high - low)
                         for x, y in zip(a, b))
    raise AssertionError(z)


COLORS = [palette(i) for i in range(256)]


def reference(w, h, heights):
    """Scalar oracle: sample clamped scanlines directly, never tile or pack."""
    out = bytearray(w * h * 4)
    for y in range(h):
        r = y * w
        top = max(y - 1, 0) * w
        bot = min(y + 1, h - 1) * w
        for x in range(w):
            left, right = max(0, x - 1), min(w - 1, x + 1)
            z = heights[r + x]
            east = heights[top + right] + 2 * heights[r + right] + heights[bot + right]
            west = heights[top + left] + 2 * heights[r + left] + heights[bot + left]
            south = heights[bot + left] + 2 * heights[bot + x] + heights[bot + right]
            north = heights[top + left] + 2 * heights[top + x] + heights[top + right]
            dot = 2 * (east - west) + south - north
            # int() truncates toward zero, as the C filter's dot / 4 does.
            relief = max(96, min(244, 192 + int(dot / 4)))
            color = [min(255, c * relief // 192) for c in COLORS[z]]
            low = min(heights[r + left], heights[r + right], heights[top + x], heights[bot + x])
            interval = 16 if z < 96 else 12
            if low < 96 <= z:
                color = [(c + 2 * k) // 3 for c, k in zip(color, (253, 232, 175))]
            elif low // interval < z // interval:
                strength = 4 if (z // interval) % 4 == 0 else 2
                color = [(c * (12 - strength) + k * strength) // 12
                         for c, k in zip(color, (23, 53, 63))]
            i = 4 * (r + x)
            out[i:i + 4] = bytes((*color, 255))
    return out


def check_frame(got, expected, width):
    if len(got) != len(expected):
        raise ValueError(f"readback length {len(got)}, expected {len(expected)}")
    if got != expected:
        i = next(i for i, (a, b) in enumerate(zip(got, expected)) if a != b)
        y, x = divmod(i // 4, width)
        raise ValueError(f"pixel ({x},{y}) channel {'RGBA'[i % 4]}: got {got[i]}, expected {expected[i]}")


@lru_cache(maxsize=8192)
def lattice(i, j):
    n = (i * 0x1F1F1F1F + j * 0x78DDE6E5 + 733) & 0xFFFFFFFF
    n = ((n ^ (n >> 16)) * 0x45D9F3B) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 32767.5 - 1


def noise(x, y):
    i, j = math.floor(x), math.floor(y)
    u, v = x - i, y - j
    u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
    a = (1 - u) * lattice(i, j) + u * lattice(i + 1, j)
    b = (1 - u) * lattice(i, j + 1) + u * lattice(i + 1, j + 1)
    return (1 - v) * a + v * b


def island_chain(w, h):
    """Fictional wind-cut islands; not a DEM of the board's location."""
    heights = bytearray(w * h)
    # Centre, longitudinal and transverse radii, and height.
    peaks = ((-.35, -.06, .32, .22, 221), (.09, -.27, .23, .14, 189),
             (.49, -.29, .20, .13, 138), (.18, .28, .28, .14, 196),
             (.49, .11, .20, .11, 175), (-.68, .31, .12, .09, 141),
             (-.12, .43, .11, .07, 119))
    for j in range(h):
        y = (j + .5) / h - .5
        for i in range(w):
            x = 1.65 * ((i + .5) / w - .5)
            u = x + .060 * noise(x * 7, y * 7) + .016 * noise(17 * x, 17 * y)
            v = y + .056 * noise(6 * x + 17, 6 * y) + .014 * noise(23 * x, 23 * y)
            massif = 0.
            for cx, cy, rx, ry, high in peaks:
                dx, dy = u - cx, v - cy
                a, b = (dx - .40 * dy) / rx, (dy + .40 * dx) / ry
                massif = max(massif, high * math.exp(-.90 * (a * a + b * b)))
            bed = 19 + 10 * noise(4 * u, 4 * v)
            detail = (18 * noise(13 * u, 13 * v) + 9 * noise(31 * u, 31 * v)
                      + 4 * noise(68 * u, 68 * v))
            heights[j * w + i] = max(0, min(255, round(bed + massif + detail)))
    return heights


def render_rgb(args, w, h, heights):
    # Board mode limits each side to 257 (README.md).
    dims = dimensions(w, h, 257 if args.mode == "board" else MAX_SIDE)
    exe = args.build.resolve() / "relief"
    cmd = [str(exe), "--" + args.mode, str(exe.parent), args.kernel, *map(str, dims)]
    env = os.environ.copy()
    if args.private_runtime:
        if args.mode != "board":
            raise ValueError("--private-runtime is for supervised board mode only")
        prefix = args.private_runtime.resolve(strict=True)
        rt = prefix / "probe-runtime"
        cmd[:0] = [str(rt / "ld-linux-aarch64.so.1"), "--inhibit-cache",
                   "--library-path", f"{rt}:{prefix / 'lib'}"]
        env.update(VK_DRIVER_FILES=str(prefix / "share/vulkan/icd.d/powervr_mesa_icd.aarch64.json"),
                   PVR_I_WANT_A_BROKEN_VULKAN_DRIVER="1")
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in.u8", Path(tmp) / "out.rgba"
        src.write_bytes(heights)
        subprocess.run([*cmd, src, dst, *(["--sample"] if args.sample else [])],
                       check=True, timeout=30, env=env)
        if args.oracle == "native":
            # Never check against the upload palette: two identically damaged
            # palettes could otherwise yield a false pass.
            canonical = Path(tmp) / "canonical.rgba"
            canonical.write_bytes(b"".join(bytes((*c, 255)) for c in COLORS))
            with src.open("rb") as stream:
                return cpu_rgb(exe.parent, canonical, w, h, stdin=stream, match=dst)
        with dst.open("rb") as f:
            frame = f.read(w * h * 4 + 1)
        check_frame(frame, reference(w, h, heights), w)
        return strip_alpha(frame)


def cpu_rgb(build, palette_path, w, h, heights=None, *, stdin=None, match=None):
    cmd = [build / "relief-cpu", palette_path, str(w), str(h)]
    if match is not None:
        cmd.extend(["--match-rgba", match])
    result = subprocess.run(cmd, input=heights, stdin=stdin, stdout=subprocess.PIPE,
                            timeout=30, check=True)
    header = f"P6\n{w} {h}\n255\n".encode("ascii")
    if not result.stdout.startswith(header) or len(result.stdout) != len(header) + w * h * 3:
        raise ValueError("unexpected CPU filter output")
    return memoryview(result.stdout)[len(header):]


def strip_alpha(frame):
    rgb = bytearray(len(frame) // 4 * 3)
    for i in range(3):
        rgb[i::3] = frame[i::4]
    return rgb


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmd = p.add_subparsers(dest="command", required=True)
    lut = cmd.add_parser("palette", help="build the 1 KiB RGBX upload table")
    lut.add_argument("output", type=Path)
    demo = cmd.add_parser("terrain", help="generate a fictional archipelago as a binary PGM")
    demo.add_argument("width", type=int)
    demo.add_argument("height", type=int)
    demo.add_argument("output", type=Path)
    ref = cmd.add_parser("reference", help="render with the CPU only")
    cpu = cmd.add_parser("cpu", help="export via the native streaming filter; no GPU or Python pixel loop")
    cpu.add_argument("build", type=Path)
    vk = cmd.add_parser("render", help="run Vulkan once; compare every RGBA byte before exporting")
    vk.add_argument("mode", choices=("software", "board"))
    vk.add_argument("build", type=Path)
    vk.add_argument("kernel", choices=("direct", "tiled", "raster", "export", "raster-table", "export-table"))
    vk.add_argument("--oracle", choices=("native", "python"), default="native",
                    help="independent pixel checker; never disables validation")
    vk.add_argument("--private-runtime", metavar="PREFIX", type=Path)
    vk.add_argument("--sample", action="store_true",
                    help="print host submit/fence latency for this same single submission")
    for c in (ref, cpu, vk):
        c.add_argument("input", type=Path)
        c.add_argument("output", type=Path)
    args = p.parse_args()
    if args.output.exists() or args.output.is_symlink():
        raise ValueError(f"output already exists: {args.output}")
    if args.command == "palette":
        with args.output.open("xb") as f:
            f.write(b"".join(bytes((*c, 255)) for c in COLORS))
        return
    if args.command == "terrain":
        w, h = dimensions(args.width, args.height)
        write_netpbm(args.output, "P5", w, h, island_chain(w, h))
        return
    w, h, heights = read_pgm(args.input)
    if args.command == "cpu":
        build = args.build.resolve(strict=True)
        rgb = cpu_rgb(build, build / "palette.rgba", w, h, heights)
        write_netpbm(args.output, "P6", w, h, rgb)
        print(f"CPU filter (no Vulkan): {w}x{h}, {args.output}")
        return
    if args.command == "render":
        rgb = render_rgb(args, w, h, heights)
        mode = f"{args.mode} Vulkan, {args.oracle}-verified"
    else:
        rgb = strip_alpha(reference(w, h, heights))
        mode = "scalar CPU"
    write_netpbm(args.output, "P6", w, h, rgb)
    print(f"{mode}: {w}x{h}, {args.output}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"atlas: {exc}")
