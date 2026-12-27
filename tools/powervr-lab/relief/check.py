#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the Vulkan paths on lavapipe. Never submit in board mode."""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from atlas import check_frame, read_pgm, reference


def cases():
    yield "deep", 1, 1, b"\0"
    yield "summit", 1, 1, b"\xff"
    yield "one-column", 1, 19, bytes((i * 31) % 256 for i in range(19))
    yield "all-heights", 256, 1, bytes(range(256))
    yield "one-tile", 8, 8, bytes([95, 95, 95, 96, 96, 95, 96, 95]) * 8
    # 17x13 is 221 heights, so its last packed u32 word is partly padding.
    for name, w, h in (("halo", 9, 9), ("word-tail", 17, 13), ("partial-xy", 129, 97),
                       ("wide-tail", 4095, 2)):
        data = bytes(((x * 73) ^ (y * 51) ^ ((x * y) >> 2)) & 255
                     for y in range(h) for x in range(w))
        yield name, w, h, data


def must_reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise RuntimeError("negative control accepted")


def cpu_case(argv, w, h, heights, rgba):
    cmd = [*argv, str(w), str(h)]
    res = subprocess.run(cmd, input=heights, capture_output=True, check=True, timeout=30)
    rgb = bytearray(w * h * 3)
    for ch in range(3):
        rgb[ch::3] = rgba[ch::4]
    if res.stdout != f"P6\n{w} {h}\n255\n".encode() + rgb:
        raise ValueError(f"CPU RGB differs for {w}x{h}: {argv[0]}")
    if (w, h) == (17, 13):
        for invalid in (heights[:-1], heights + b"\0"):
            result = subprocess.run(cmd, input=invalid, capture_output=True, timeout=30)
            if result.returncode != 1 or b"heights input" not in result.stderr:
                raise ValueError("CPU filter did not reject the malformed raster")


def bad_palette(build, path):
    # Send an actual, valid but wrong palette through Vulkan. The front end
    # must reject the readback and leave no seemingly successful PPM behind.
    bad = path / "bad-build"
    bad.mkdir()
    for name in ("export.spv", "relief", "relief-cpu"):
        (bad / name).symlink_to(build / name)
    lut = bytearray((build / "palette.rgba").read_bytes())
    lut[0] ^= 127
    (bad / "palette.rgba").write_bytes(lut)
    src, out = path / "black.pgm", path / "wrong.ppm"
    src.write_bytes(b"P5\n1 1\n255\n\0")
    for oracle in ("native", "python"):
        result = subprocess.run([sys.executable, "-B", Path(__file__).with_name("atlas.py"),
                                 "render", "software", bad, "export", src, out, "--oracle", oracle],
                                capture_output=True, timeout=40)
        if result.returncode != 1 or b"pixel (0,0) channel R:" not in result.stderr or out.exists():
            raise RuntimeError(f"{oracle}: altered-palette control failed")
    (bad / "export-table.spv").symlink_to(build / "export-table.spv")
    tones = bytearray((build / "tones.rgba").read_bytes())
    tones[(192 - 96) * 672 * 4] ^= 127  # flat black: plain bank, h=0
    (bad / "tones.rgba").write_bytes(tones)
    result = subprocess.run([sys.executable, "-B", Path(__file__).with_name("atlas.py"),
                             "render", "software", bad, "export-table", src, out],
                            capture_output=True, timeout=40)
    if result.returncode != 1 or b"pixel (0,0) channel R:" not in result.stderr or out.exists():
        raise RuntimeError("altered tone table did not fail independent readback verification")


def run(build, arm64, path):
    raster = path / "in.u8"
    builds = dict.fromkeys(("direct", "tiled"), build)
    for variant, assets in (("raster", ("screen.spv", "raster.spv")), ("export", ("export.spv",)),
                            ("raster-table", ("screen.spv", "raster-table.spv")),
                            ("export-table", ("export-table.spv",))):
        thin = path / variant
        thin.mkdir()
        lut = "tones.rgba" if variant.endswith("-table") else "palette.rgba"
        for name in (*assets, "relief", lut):
            (thin / name).symlink_to(build / name)
        builds[variant] = thin
    for name, w, h, heights in cases():
        raster.write_bytes(heights)
        expected = reference(w, h, heights)
        if name in ("deep", "summit"):
            exact = {"deep": (8, 32, 55, 255), "summit": (251, 242, 216, 255)}
            check_frame(expected, bytes(exact[name]), w)
        cpu_case([build / "relief-cpu", build / "palette.rgba"], w, h, heights, expected)
        if arm64:
            cpu_case(["qemu-aarch64", arm64 / "relief-cpu", arm64 / "palette.rgba"],
                     w, h, heights, expected)
        for kernel, shaders in builds.items():
            out = path / f"{name}.{kernel}.rgba"
            subprocess.run([build / "relief", "--software", shaders, kernel,
                            str(w), str(h), raster, out], check=True, timeout=30)
            actual = out.read_bytes()
            check_frame(actual, expected, w)
            if name == "word-tail":
                must_reject(check_frame, actual[:-1], expected, w)
                corrupt = actual[:-1] + bytes([actual[-1] ^ 1])
                must_reject(check_frame, corrupt, expected, w)
                must_reject(check_frame, actual[-4*w:] + actual[:-4*w], expected, w)
        if name == "partial-xy":
            broken = bytearray(expected)
            broken[(w * 65 + 1) * 4 + 3] = 0
            for data, diagnostic in ((broken, b"pixel (1,65) channel A"), (broken[:-1], b"readback length")):
                target = path / "broken.rgba"
                target.write_bytes(data)
                for argv in ([[build / "relief-cpu", build / "palette.rgba"]] +
                             ([["qemu-aarch64", arm64 / "relief-cpu", arm64 / "palette.rgba"]] if arm64 else [])):
                    res = subprocess.run([*argv, str(w), str(h), "--match-rgba", target],
                                         input=heights, capture_output=True, timeout=30)
                    if res.returncode != 1 or diagnostic not in res.stderr:
                        raise ValueError(f"checker did not diagnose {diagnostic!r}")
        print(f"{name}: {w}x{h}, all {len(builds)} Vulkan paths and CPU RGB match", flush=True)

    pgm = path / "bytes.pgm"
    pgm.write_bytes(b"P5\n# fixture\n3 1\n255\n\n #")
    if read_pgm(pgm) != (3, 1, b"\n #"):
        raise RuntimeError("lost a whitespace or '#' height")
    pgm.write_bytes(b"P5\n3 1\n255\n12")
    must_reject(read_pgm, pgm)
    pgm.write_bytes(b"P5\n3 1\n255\n1234")
    must_reject(read_pgm, pgm)
    bad_palette(build, path)
    if arm64:
        print("AArch64 CPU filter checked under QEMU (no GPU).")
    print("Software pixels, malformed input, corrupted palette and readback rejection controls passed.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("build", type=Path)
    p.add_argument("--arm64-cpu-build", type=Path, help="also run its static NEON filter under qemu-aarch64")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(args.build.resolve(strict=True), args.arm64_cpu_build, Path(tmp))
