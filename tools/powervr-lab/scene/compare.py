#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Compare fixed-view LODs inside the terrain silhouette, not the background."""
import argparse
import json
import math
from pathlib import Path

W, H = 960, 600


def pixels(path):
    header = f"P6\n{W} {H}\n255\n".encode()
    raw = path.read_bytes()
    if not raw.startswith(header) or len(raw) != len(header) + W * H * 3:
        raise ValueError(f"{path}: expected {W}x{H} RGB PPM")
    return raw[len(header):]


def metrics(ref, sample, sky):
    # Exclude only pixels which are background in *both* images. This
    # includes silhouette mismatches and avoids inflating quality with sky.
    hist = [0] * 256
    squared = count = 0
    for i in range(0, len(sky), 3):
        a, b = ref[i:i+3], sample[i:i+3]
        if a == b and a == sky[i:i+3]:
            continue
        err = [abs(x-y) for x, y in zip(a, b)]
        squared += sum(v*v for v in err)
        hist[max(err)] += 1
        count += 1
    if not count:
        raise ValueError("empty terrain silhouette")
    rank = math.ceil(.99 * count)
    for value, freq in enumerate(hist):
        rank -= freq
        if rank <= 0:
            break
    return {"foreground_pixels": count, "rmse_rgb8": math.sqrt(squared / (count * 3)),
            "p99_max_channel_abs_rgb8": value, "max_channel_abs_rgb8": max(i for i, n in enumerate(hist) if n)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "candidate", "sky_only"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    print(json.dumps(metrics(pixels(args.reference), pixels(args.candidate), pixels(args.sky_only))))
