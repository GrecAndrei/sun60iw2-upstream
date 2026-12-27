#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Describe the documented KMD metadata for the pinned A733 firmware, not its code."""
import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

FW_SHA = "1db1c399c17401d1f79d46c880db81c724d748c784d4639433b076aba2f9c0d2"
ENUM_SHA = "d3d9c39a514a0b90dcd8756e9058e89e059fc51c19670766ed30d9d0cc4c84a5"
MAP_SHA = "8fa613f77f42c651135fa208a74c0d68ec01f827976bf895ef277139a0fc6ac2"
HEADER = struct.Struct("<4IQIIHHIII")  # struct pvr_fw_info_header


def pinned(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"unexpected {path.name}; this check is for the sealed set only")
    return data


def inspect(kernel, firmware):
    driver = kernel / "drivers/gpu/drm/imagination"
    enums = pinned(driver / "pvr_rogue_fwif_dev_info.h", ENUM_SHA).decode("ascii")
    mapping = pinned(driver / "pvr_device_info.c", MAP_SHA).decode("ascii")
    data = pinned(firmware, FW_SHA)
    end = len(data) - 4096
    info, size, count, entry, bvnc, page, flags, major, minor, build, length, _ = (
        HEADER.unpack_from(data, end))
    # BVNC 36.56.104.183 as four 16-bit fields: 0x24, 0x38, 0x68, 0xb7.
    if (info, size, count, entry, bvnc, page, flags) != (
            3, HEADER.size, 6, 24, 0x00240038006800b7, 4096, 1):
        raise ValueError("unexpected driver ABI header")
    if not 32 <= length <= end:
        raise ValueError("invalid device-info section length")
    devinfo = memoryview(data)[end - length:end]
    counts = struct.unpack_from("<4Q", devinfo)
    if 32 + 8 * sum(counts) > len(devinfo):
        raise ValueError("invalid device-info array lengths")
    offset = 32
    arrays = []
    for n in counts:
        arrays.append(struct.unpack_from(f"<{n}Q", devinfo, offset))
        offset += 8 * n
    brns, erns, features, params = arrays

    def present(prefix, words):
        names = re.findall(r"^\s*PVR_FW_HAS_" + prefix + r"_(\w+)(?: = 0)?,",
                           enums, re.MULTILINE)
        mask = sum(word << (64 * ix) for ix, word in enumerate(words))
        if mask >> len(names):
            raise ValueError(f"unmapped {prefix} bits")
        return [name for ix, name in enumerate(names) if mask & (1 << ix)]

    # Only entries with value_offset consume a parameter, in enum bit order.
    values = set(re.findall(r"^\s*FEATURE_MAPPING_VALUE\((\w+),", mapping, re.MULTILINE))
    enabled = present("FEATURE", features)
    parameters = dict(zip((name for name in enabled if name in values), params, strict=True))
    quirks = list(map(int, present("BRN", brns)))
    enhancements = list(map(int, present("ERN", erns)))
    # pvr_drv.c exposes a subset of the firmware bits through DEV_QUERY.
    return {
        "bvnc": ".".join(str((bvnc >> i) & 0xffff) for i in (48, 32, 16, 0)),
        "version": f"{major}.{minor}", "build": build, "flags": flags,
        "brn": quirks, "ern": enhancements, "features": enabled, "parameters": parameters,
        "expected_queries_7_2_9": {
            "musthave_quirks": [q for q in (47217, 49927, 62269) if q in quirks],
            "other_quirks": [q for q in (48545, 51764) if q in quirks],
            "enhancements": [n for n in (35421, 42064) if n in enhancements],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, help="7.2.9 trial kernel source")
    parser.add_argument("firmware", type=Path, help="sealed .183 firmware file")
    args = parser.parse_args()
    try:
        print(json.dumps(inspect(args.kernel, args.firmware), indent=2))
    except (OSError, ValueError, struct.error) as exc:
        sys.exit(f"firmware-contract: {exc}")


if __name__ == "__main__":
    main()
