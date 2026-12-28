#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Install a verified module-root package matching the running designated board.

The package contains lib/modules/RELEASE and original built-in metadata.
Install the controlled USB modprobe policy before invoking this helper.
"""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

ROOT_UUID = "6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf"


def ordered_modules(source):
    result = []
    order = source / "modules.order"
    if order.is_symlink() or not order.resolve().is_relative_to(source.resolve()) or not order.is_file():
        raise ValueError("unsafe module-order metadata")
    for line in order.read_text().splitlines():
        name = line.removesuffix(".o") + ".ko" if line.endswith(".o") else line
        relative = Path(name)
        path = source / relative
        if (relative.is_absolute() or ".." in relative.parts or relative.suffix != ".ko"
                or path.is_symlink() or not path.resolve().is_relative_to(source.resolve())
                or not path.is_file()):
            raise ValueError("unsafe ordered module path")
        result.append(relative)
    if not result or len(result) != len(set(result)):
        raise ValueError("empty or duplicated module order")
    return result


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def install(source, vermagic):
    release = os.uname().release
    uuid = subprocess.check_output(["findmnt", "-nro", "UUID", "-T", "/boot"], text=True).strip()
    if os.geteuid() != 0 or uuid != ROOT_UUID or vermagic.split()[0] != release:
        raise ValueError("wrong board, privileges or running release")
    source = source / "lib/modules" / release
    paths = ordered_modules(source)
    expected = {}
    target_path = Path("/lib/modules") / release
    if target_path.is_symlink():
        raise ValueError("unsafe installed release directory")
    target = target_path.resolve()
    order_path = target / "modules.order"
    if order_path.is_symlink() or not order_path.resolve().is_relative_to(target):
        raise ValueError("unsafe installed module order")
    for relative in paths:
        path = source / relative
        actual = subprocess.check_output(["modinfo", "-F", "vermagic", str(path)], text=True).strip()
        if actual != vermagic:
            raise ValueError("module full vermagic mismatch")
        expected[relative] = digest(path)
    for name in ("modules.builtin", "modules.builtin.modinfo"):
        relative = Path(name)
        path = source / relative
        if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()) or not path.is_file():
            raise ValueError("unsafe built-in metadata path")
        expected[relative] = digest(path)
    # Preflight all destinations before changing any payload.
    for relative, checksum in expected.items():
        destination = target / relative
        if destination.is_symlink() or not destination.resolve().is_relative_to(target):
            raise ValueError("unsafe installed module destination")
        if destination.exists() and digest(destination) != checksum:
            raise ValueError("refusing to overwrite differing installed payload")
    for relative, checksum in expected.items():
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
            temporary.write((source / relative).read_bytes())
            staged = Path(temporary.name)
        try:
            if digest(staged) != checksum:
                raise ValueError("module package changed during copying")
            staged.chmod(0o644)
            os.replace(staged, destination)
        finally:
            staged.unlink(missing_ok=True)
    # depmod expects installed .ko names, not the build's .o names.
    with tempfile.NamedTemporaryFile(dir=target, delete=False) as temporary:
        temporary.write("".join(str(p) + "\n" for p in paths).encode())
        staged = Path(temporary.name)
    try:
        staged.chmod(0o644)
        os.replace(staged, order_path)
    finally:
        staged.unlink(missing_ok=True)
    subprocess.run(["depmod", "-a", release], check=True)
    print(f"Installed {len(paths)} modules; full vermagic and copied hashes verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module_root", type=Path)
    parser.add_argument("--vermagic", required=True)
    args = parser.parse_args()
    install(args.module_root.resolve(), args.vermagic)
