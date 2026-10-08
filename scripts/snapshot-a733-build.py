#!/usr/bin/env python3
"""Seal a validated Image/DTB/module set in a new read-only host artifact bundle."""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile

SCRIPT_DIR = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("build_check", SCRIPT_DIR / "check-a733-build.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def snapshot(kernel, output):
    if output.exists():
        raise ValueError("refusing to overwrite an existing bundle")
    build_set = check.validate(kernel)
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".build-snapshot-", dir=output.parent))
    try:
        paths = set(build_set["sha256"]) | {".config", "include/config/kernel.release",
                                            "System.map", "Module.symvers"}
        tree = staging / "tree"
        for relative in sorted(paths):
            destination = tree / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(kernel / relative, destination)
        # Validate copied payload/config/metadata, not merely the source checkout.
        copied = check.validate(tree)
        if copied != build_set:
            raise ValueError("snapshot differs from source build set")
        (staging / "build-set.json").write_text(json.dumps(copied, indent=2) + "\n")
        (staging / "README.md").write_text(
            "# A733 host-only build snapshot\n\n"
            f"Release: `{copied['release']}`.\n\nFull vermagic: `{copied['vermagic']}`.\n\n"
            "Exact Image/DTB, AIC8800 module pair, original module index inputs,\n"
            "embedded/active config, release metadata, System.map and Module.symvers\n"
            "were copied and revalidated. Verify with `sha256sum -c SHA256SUMS`.\n"
            "Files are read-only, not filesystem-immutable. No board deployment or\n"
            "hardware success is implied. Keep the proven 7.1.3 fallback unchanged.\n"
            "Original modules.order may use .o entries; installers normalize these\n"
            "to installed .ko paths. Do not mix this bundle with another release.\n")
        hashes = {p.relative_to(staging).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in staging.rglob("*") if p.is_file()}
        (staging / "SHA256SUMS").write_text("".join(
            f"{digest}  {name}\n" for name, digest in sorted(hashes.items())))
        for path in staging.rglob("*"):
            if path.is_file():
                path.chmod(0o444)
        os.rename(staging, output)
        print(f"Sealed and validated: {output} ({copied['release']})")
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("output", type=Path, help="new artifact directory; never overwritten")
    args = parser.parse_args()
    snapshot(args.kernel.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
