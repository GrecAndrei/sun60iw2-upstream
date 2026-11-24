#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Measure completed offscreen software animation sessions, not board FPS."""
import argparse
import hashlib
import json
import os
import platform
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

from compare import pixels


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("exe", "assets", "new_json"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    if platform.machine() != "x86_64" or "LD_PRELOAD" in os.environ:
        p.error("x86-64 workstation only, without preloads")
    if args.new_json.exists():
        p.error("output already exists")
    grids = ("32", "64", "128", "water")
    times = {n: [] for n in grids}
    hashes = {}
    env = {**os.environ, "LIBGL_ALWAYS_SOFTWARE": "1", "GALLIUM_DRIVER": "llvmpipe",
           "LP_NUM_THREADS": "2"}
    frames = 24
    # All sessions have the same orbit and frame count. A final readback
    # forces completion; it doesn't add a readback or stall per frame.
    with tempfile.TemporaryDirectory() as td:
        dst = Path(td) / "last.ppm"
        env["MESA_SHADER_CACHE_DIR"] = td
        for r in range(-1, 8):
            order = grids if r < 4 else grids[::-1]
            shift = max(0, r) % len(order)
            for n in order[shift:] + order[:shift]:
                start = time.perf_counter_ns()
                res = subprocess.run([args.exe.resolve(), "software", args.assets, str(n),
                                      dst, str(frames), "-44"], env=env, capture_output=True,
                                     text=True, timeout=90, check=True)
                dt = time.perf_counter_ns() - start
                if "llvmpipe" not in res.stdout + res.stderr:
                    raise RuntimeError("missing software renderer identity")
                digest = hashlib.sha256(pixels(dst)).hexdigest()
                if digest != hashes.setdefault(n, digest):
                    raise RuntimeError("final frame changed between identical sessions")
                dst.unlink()
                if r >= 0:
                    times[n].append(dt)
    results = {"session_frames": frames, "rounds": 8, "cpu_affinity": sorted(os.sched_getaffinity(0)),
               "lp_num_threads": 2, "renderer_log": res.stdout + res.stderr, "final_rgb_sha256": hashes,
               "executable_sha256": hashlib.sha256(args.exe.read_bytes()).hexdigest(),
               "assets_sha256": {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                                 for f in sorted(args.assets.iterdir()) if f.is_file()},
               "session_ns": times, "median_session_ms": {n: statistics.median(t) / 1e6
                                                           for n, t in times.items()}}
    with args.new_json.open("x") as f:
        json.dump(results, f, indent=2)
        f.write("\n")
    print(results["median_session_ms"])


if __name__ == "__main__":
    main()
