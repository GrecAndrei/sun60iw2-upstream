#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Measure full-frame texture error, including the horizon (not just terrain)."""
import argparse
import hashlib
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

from compare import H, W, pixels


def errors(reference, candidate):
    delta = ImageChops.difference(Image.frombytes("RGB", (W, H), reference),
                                  Image.frombytes("RGB", (W, H), candidate))
    squared = sum(count * (i % 256)**2 for i, count in enumerate(delta.histogram()))
    r, g, b = delta.split()
    hist = ImageChops.lighter(ImageChops.lighter(r, g), b).histogram()

    def quantile(f):
        rank = math.ceil(W * H * f)
        for value, count in enumerate(hist):
            rank -= count
            if rank <= 0:
                return value
    return {"rmse_rgb8": math.sqrt(squared / (3 * W * H)),
            "p99_pixel_max": quantile(.99), "p999_pixel_max": quantile(.999),
            "max": quantile(1), "pixels_gt_8": sum(hist[9:])}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("exe", "reference", "candidate", "new_json"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    if args.new_json.exists():
        cli.error("output exists")
    env = {**os.environ, "GALLIUM_DRIVER": "llvmpipe", "LIBGL_ALWAYS_SOFTWARE": "1",
           "LP_NUM_THREADS": "2"}
    stats = {}
    with tempfile.TemporaryDirectory() as temp:
        for yaw in (-44, 28, 117):
            rgb = []
            for tag, assets in (("ref", args.reference), ("test", args.candidate)):
                out = Path(temp) / f"{tag}-{yaw}.ppm"
                proc = subprocess.run([args.exe.resolve(), "software", assets, "water", out,
                                       "1", str(yaw), "0"], check=True, capture_output=True,
                                      text=True, env=env, timeout=45)
                if "llvmpipe" not in proc.stderr:
                    raise RuntimeError("software renderer identity missing")
                rgb.append(pixels(out))
            stats[yaw] = {**errors(*rgb), "rgb_sha256": [hashlib.sha256(x).hexdigest() for x in rgb]}
    report = {"scope": "full 960x600 frame; absolute channel differences in RGB8",
              "renderer": proc.stderr.strip(), "views": stats}
    with args.new_json.open("x") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    for yaw, result in stats.items():
        print(f"{yaw:4}: RMSE {result['rmse_rgb8']:.3f}, p99 {result['p99_pixel_max']}, max {result['max']}")


if __name__ == "__main__":
    main()
