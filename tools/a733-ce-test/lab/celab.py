#!/usr/bin/env python3
"""Userspace client for the LAB-only sun60i-ce raw task debugfs node."""
import struct

RAW = "/sys/kernel/debug/sun60i-ce-lab/raw"
SLOTS, SLOT = 8, 16384
MAGIC = 0x57524543
# Task-lane (CE_TLR) bits: symmetric 0, asymmetric 5, hash 10, RAES 15.
TLR_SYMM, TLR_ASYM, TLR_HASH, TLR_RAES = 1 << 0, 1 << 5, 1 << 10, 1 << 15
RES_FMT = "<iIII64I"
RES_SIZE = struct.calcsize(RES_FMT)


class Result:
    def __init__(self, raw):
        v = struct.unpack_from(RES_FMT, raw, 0)
        self.ret, self.err, self.tsr, self.isr = v[:4]
        self.desc = v[4:]
        self.slots = [raw[RES_SIZE + i * SLOT:RES_SIZE + (i + 1) * SLOT]
                      for i in range(SLOTS)]

    def ok(self):
        return self.ret == 0 and self.err == 0

    def __repr__(self):
        return "ret=%d err=%#x tsr=%#x isr=%#x" % (self.ret, self.err,
                                                   self.tsr, self.isr)


def run(tlr, comm, ctl2=0, asym=0, data_len=0, kind=0, key=-1, iv=-1,
        ctr=-1, sg=(), fill=None, prefill=0xA5):
    """sg: list of (src_slot, src_off, src_len, dst_slot, dst_off, dst_len).
    fill: dict slot -> bytes."""
    fill = fill or {}
    # The task has 8 scatter entries (CE_SG_PER_TASK). Unused ones stay zero.
    sgs = list(sg) + [(0, 0, 0, 0, 0, 0)] * (8 - len(sg))
    # Must match struct lab_req in sun60i-ce-lab.c.
    hdr = struct.pack("<7I3iII", MAGIC, tlr, kind, comm, ctl2, asym,
                      data_len, key, iv, ctr, prefill, len(sg))
    for s in sgs:
        hdr += struct.pack("<6i", *s)
    lens = [len(fill.get(i, b"")) for i in range(SLOTS)]
    hdr += struct.pack("<8I", *lens)
    payload = b"".join(fill.get(i, b"") for i in range(SLOTS))
    # The write runs the task. The result is read back from the same node.
    with open(RAW, "wb", buffering=0) as f:
        f.write(hdr + payload)
    with open(RAW, "rb") as f:
        raw = f.read(RES_SIZE + SLOTS * SLOT)
    return Result(raw)


def selftest():
    """Positive control: FIPS-197 C.1 AES-128 through the raw path."""
    key = bytes(range(16))
    pt = bytes.fromhex("00112233445566778899aabbccddeeff")
    r = run(TLR_SYMM, comm=1 << 31, ctl2=0, data_len=16, key=0,
            sg=[(1, 0, 16, 2, 0, 16)], fill={0: key, 1: pt})
    ct = r.slots[2][:16].hex()
    want = "69c4e0d86a7b0430d8cdb78070b4c55a"
    print("selftest", r, ct, "PASS" if ct == want else "FAIL")
    return ct == want


if __name__ == "__main__":
    selftest()
