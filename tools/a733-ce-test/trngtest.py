#!/usr/bin/env python3
"""Sanity checks on /dev/hwrng. These can catch a stuck/repeating/biased source;
they cannot prove entropy quality."""
import math, os, sys, collections
N = 1 << 20
fails = 0
def fail(m):
    global fails; fails += 1; print("FAIL", m)
fd = os.open("/dev/hwrng", os.O_RDONLY)
def rd(n):
    out = b""
    while len(out) < n:
        c = os.read(fd, n - len(out))
        if not c: fail("EOF"); break
        out += c
    return out
# varied read sizes
for sz in (1, 7, 31, 32, 33, 100, 4095, 4096, 4097, 10000):
    got = os.read(fd, sz)
    if not 0 < len(got) <= sz: fail(f"read {sz} returned {len(got)}")
data = rd(N)
ones = sum(bin(b).count("1") for b in data)
z = (ones - N * 4) / math.sqrt(N * 2)
print(f"monobit z={z:.2f} (|z|<4.4 expected)")
if abs(z) > 4.4: fail("monobit")
cnt = collections.Counter(data); exp = N / 256
chi = sum((cnt.get(i, 0) - exp) ** 2 / exp for i in range(256))
print(f"byte chi2={chi:.1f} (df 255, 99.99% band ~170..360)")
if not 170 < chi < 360: fail("chi2")
m = sum(data) / N
num = sum((data[i] - m) * (data[i + 1] - m) for i in range(N - 1)); den = sum((b - m) ** 2 for b in data)
r = num / den; print(f"lag-1 serial corr={r:.4f} (|r|<0.01 expected)")
if abs(r) > 0.01: fail("serial correlation")
blocks = [data[i:i + 32] for i in range(0, N, 32)]
dup = len(blocks) - len(set(blocks)); print(f"duplicate 32-byte blocks: {dup}")
if dup: fail("duplicate blocks")
# consecutive reads of 32 bytes must differ
a = rd(32); b = rd(32)
if a == b: fail("identical consecutive reads")
print("fails=%d" % fails)
sys.exit(1 if fails else 0)
