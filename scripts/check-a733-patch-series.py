#!/usr/bin/env python3
"""Verify hashes, clean git-am replay and exact tree; optionally build the replay."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parents[1]


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True).strip()


def validate(kernel, series, build):
    manifest = json.loads((series / "manifest.json").read_text())
    if manifest["format"] != "a733-wip-series-v1":
        raise ValueError("unrecognized series format")
    records = manifest["patches"]
    if not records or (series / "series").read_text().splitlines() != [r["path"] for r in records]:
        raise ValueError("series order differs from manifest")
    patches = []
    for record in records:
        patch = (series / record["path"]).resolve()
        if not patch.is_relative_to(series.resolve()) or patch.suffix != ".patch":
            raise ValueError("patch outside series directory")
        if hashlib.sha256(patch.read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError("patch checksum mismatch: " + record["path"])
        patches.append(str(patch))
    parent = WORKSPACE / "artifacts/patch-series"
    parent.mkdir(parents=True, exist_ok=True)
    worktree = Path(tempfile.mkdtemp(prefix="replay-", dir=parent))
    # Retain this unique owned tree on success or failure for review/build logs.
    run("git", "-C", str(kernel), "worktree", "add", "--detach", str(worktree), manifest["base_commit"])
    if run("git", "-C", str(worktree), "status", "--porcelain"):
        raise ValueError("replay base is not clean")
    run("git", "-C", str(worktree), "-c", "commit.gpgsign=false", "am", *patches)
    actual = run("git", "-C", str(worktree), "rev-parse", "HEAD^{tree}")
    if actual != manifest["expected_tree"]:
        raise ValueError("replayed source differs from integration tree")
    if run("git", "-C", str(worktree), "status", "--porcelain"):
        raise ValueError("replay has unexpected source changes")
    report = {"status": "pass", "patches": len(patches), "base_commit": manifest["base_commit"],
              "integration_tip": manifest["integration_tip"], "tree": actual,
              "replay_worktree": str(worktree), "build": "not requested", "hardware": "not tested"}
    (worktree / "patch-series-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Clean git-am replay and exact tree equality: PASS ({len(patches)} patches)", flush=True)
    if build:
        # Build the repository-owned defconfig, not a relabelled old binary.
        command = ["make", "-C", str(worktree), "ARCH=arm64", "CROSS_COMPILE=aarch64-linux-gnu-"]
        subprocess.run(command + ["sun60iw2_defconfig"], check=True)
        subprocess.run([str(worktree / "scripts/config"), "--file", str(worktree / ".config"),
                        "--set-str", "LOCALVERSION", "-a733-series-check"], check=True)
        subprocess.run(command + ["olddefconfig"], check=True)
        subprocess.run(command + ["-j4", "Image", "dtbs", "modules"], check=True)
        subprocess.run([str(ROOT / "scripts/check-aic8800-skeleton.sh"), str(worktree)], check=True)
        report["build_set"] = json.loads(run("python3", str(ROOT / "scripts/check-a733-build.py"), str(worktree)))
        report["build"] = "Image/DTBs/modules/AIC8800 checks passed"
        (worktree / "patch-series-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    shutil.copy2(worktree / "patch-series-validation.json", parent / "latest-validation.json")
    print("Validation report: " + str(worktree / "patch-series-validation.json"), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, default=WORKSPACE / "kernels/a733-v7.2.9")
    parser.add_argument("--series", type=Path, default=ROOT / "patches/wip/linux-v7.2.9")
    parser.add_argument("--build", action="store_true", help="clean full defconfig build (managed job recommended)")
    args = parser.parse_args()
    validate(args.kernel.resolve(), args.series.resolve(), args.build)


if __name__ == "__main__":
    main()
