#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Paired one-shot lavapipe timings. Not a board benchmark or GPU timer."""
import argparse
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from atlas import read_pgm


def digest(data):
    return hashlib.sha256(data).hexdigest()


def measure(args):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise ValueError("this timing recipe is for x86-64 workstation lavapipe only")
    if "VK_INSTANCE_LAYERS" in os.environ or "VK_LOADER_LAYERS_ENABLE" in os.environ:
        raise ValueError("use validation separately from timing")
    icd = Path(os.environ["VK_DRIVER_FILES"]).resolve(strict=True)
    build = args.build.resolve(strict=True)
    w, h, raw = read_pgm(args.input)
    golden = args.golden.read_bytes()
    header = f"P6\n{w} {h}\n255\n".encode()
    if not golden.startswith(header) or len(golden) != len(header) + 3 * w * h:
        raise ValueError("pass the matching reference P6 exported by atlas")
    if args.scope in ("raw", "tones"):
        expected = bytearray(b"\xff") * (w * h * 4)
        for ch in range(3):
            expected[ch::4] = golden[len(header) + ch::3]
        variants = (("raster", "raster-table", "export", "export-table") if args.scope == "tones"
                    else ("direct", "tiled", "raster", "export"))
        cases = [(v, None) for v in variants]
    else:
        expected = golden
        cases = [("tiled", "python"), ("tiled", "native"), ("raster", "native"), ("export", "native")]
    labels = [v if oracle is None else f"{v}/{oracle}" for v, oracle in cases]
    previous = args.baseline_cli is not None
    if previous:
        labels[0] = "previous/" + args.baseline_variant
    samples = {label: [] for label in labels}
    device = None
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in.u8", Path(tmp) / "out"
        src.write_bytes(raw)
        env = {**os.environ, "LP_NUM_THREADS": "2", "MESA_SHADER_CACHE_DIR": tmp}
        for rep in range(-1, args.rounds):
            # Warm each once; then rotate every case through every position.
            order = list(range(4))
            if rep >= 0:
                if rep // 4 % 2:
                    order.reverse()
                n = rep % 4
                order = order[n:] + order[:n]
            for i in order:
                variant, oracle = cases[i]
                if previous and i == 0:
                    cmd = [sys.executable, "-B", args.baseline_cli, "render", "software",
                           args.baseline_build, args.baseline_variant, args.input, dst]
                elif oracle:
                    cmd = [sys.executable, "-B", Path(__file__).with_name("atlas.py"), "render", "software",
                           build, variant, args.input, dst, "--oracle", oracle]
                else:
                    cmd = [build / "relief", "--software", build, variant, str(w), str(h), src, dst]
                start = time.perf_counter_ns()
                result = subprocess.run(cmd, check=True, env=env, capture_output=True, text=True, timeout=90)
                elapsed = time.perf_counter_ns() - start
                line = next((s for s in result.stdout.splitlines() if s.startswith("device: ")), "")
                if "driver=llvmpipe " not in line or (device is not None and device != line):
                    raise RuntimeError("missing or changing lavapipe identity: " + line)
                device = line
                if dst.read_bytes() != expected:
                    raise RuntimeError(f"{labels[i]}: output differs from golden")
                dst.unlink()
                if rep >= 0:
                    samples[labels[i]].append(elapsed)
    return {
        "scope": args.scope, "extent": [w, h], "rounds": args.rounds,
        "device": device, "icd_sha256": digest(icd.read_bytes()),
        "cpu_affinity": sorted(os.sched_getaffinity(0)), "lp_num_threads": 2,
        "raw_heights_sha256": digest(raw), "golden_ppm_sha256": digest(golden),
        "previous_cli_sha256": digest(args.baseline_cli.read_bytes()) if previous else None,
        "previous_build_sha256": {p.name: digest(p.read_bytes()) for p in sorted(args.baseline_build.iterdir())
                                  if p.is_file()} if previous else None,
        "build_sha256": {p.name: digest(p.read_bytes()) for p in sorted(build.iterdir())
                         if p.is_file() and (p.suffix in (".spv", ".rgba") or p.name in ("relief", "relief-cpu"))},
        "wall_ns": samples, "median_ms": {k: statistics.median(v) / 1e6 for k, v in samples.items()},
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scope", choices=("raw", "tones", "checked"))
    for arg in ("build", "input", "golden", "output"):
        p.add_argument(arg, type=Path)
    p.add_argument("--rounds", type=int, choices=(4, 8, 12), default=8)
    p.add_argument("--baseline-cli", type=Path, help="frozen previous atlas.py for the first checked case")
    p.add_argument("--baseline-build", type=Path, help="matching previous native binary/shader directory")
    p.add_argument("--baseline-variant", choices=("direct", "tiled", "raster", "export"), default="tiled")
    args = p.parse_args()
    if args.output.exists():
        p.error("output must be new")
    if bool(args.baseline_cli) != bool(args.baseline_build) or (args.baseline_cli and args.scope != "checked"):
        p.error("supply both baseline paths in checked scope only")
    data = measure(args)
    with args.output.open("x") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    print(json.dumps(data["median_ms"]))
