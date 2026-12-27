#!/usr/bin/env python3
"""Put a mainline U-Boot and an open BL31 in the A733 boot package.

SCP and the item table come from an existing package. BL31 (bl31.bin, linked at
0x48001000) gets the one-page "monitor" header boot0 needs in front of it.
"""
import argparse
import hashlib
import struct
from pathlib import Path

# the checksum is taken with SEED in its field, as in the base package
HEAD, ITEM, SEED = 64, 368, 0x5F0A6C39
# the package must end before the first partition
MAGIC, MAX_SIZE = 0x89119800, 16760832


def words_sum(data):
    return sum(struct.unpack(f"<{len(data) // 4}I", data)) & 0xFFFFFFFF


def monitor(bl31):
    head = bytearray(0x1000)
    struct.pack_into("<I8s", head, 0, 0x14000400, b"monitor")  # b . + 0x1000
    head[0x1C:0x24] = b"CHKv1.0\0"
    head[0x24:0x2C] = b"monitor\0"
    struct.pack_into("<I", head, 0x2C, 0x48000000)  # load address
    return bytes(head) + bl31


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", type=Path, required=True, help="existing boot_package.fex")
    ap.add_argument("--u-boot", type=Path, required=True, help="u-boot.bin")
    ap.add_argument("--bl31", type=Path, help="TF-A bl31.bin; default: keep the monitor of the base")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()

    base = args.base.read_bytes()
    magic, stored = struct.unpack_from("<2I", base, 16)
    count, size = struct.unpack_from("<2I", base, 32)
    check = bytearray(base[:size])
    struct.pack_into("<I", check, 20, SEED)
    if magic != MAGIC or words_sum(bytes(check)) != stored:
        raise SystemExit("base package: bad magic or checksum")

    new = {"u-boot": args.u_boot.read_bytes()}
    if args.bl31:
        new["monitor"] = monitor(args.bl31.read_bytes())
    head = bytearray(base[:HEAD + ITEM * count])
    first = min(struct.unpack_from("<I", base, HEAD + ITEM * i + 64)[0] for i in range(count))
    body = bytearray()
    for i in range(count):
        entry = HEAD + ITEM * i
        name = base[entry:entry + 64].split(b"\0")[0].decode()
        offset, length = struct.unpack_from("<2I", base, entry + 64)
        data = new.pop(name, base[offset:offset + length])
        struct.pack_into("<2I", head, entry + 64, first + len(body), len(data))
        print(f"{name:8} {first + len(body):#8x} {len(data):#8x} {hashlib.sha256(data).hexdigest()}")
        body += data + bytes(-len(data) % 1024)  # each item is padded to 1 KiB
    if new:
        raise SystemExit(f"base package has no item {', '.join(new)}")
    out = bytearray(head) + bytes(first - len(head)) + body
    out += bytes(-len(out) % 16384)
    if len(out) > MAX_SIZE:
        raise SystemExit("package does not fit before the first partition")
    struct.pack_into("<I", out, 36, len(out))
    # the sum covers the header with SEED in place, and then replaces it
    struct.pack_into("<I", out, 20, SEED)
    struct.pack_into("<I", out, 20, words_sum(bytes(out)))
    args.output.write_bytes(out)
    print(f"package  {len(out)} bytes {hashlib.sha256(out).hexdigest()}")


if __name__ == "__main__":
    main()
