#!/usr/bin/env python3
"""A733 CE asymmetric unit and PRNG/DRBG behaviour checks (LAB raw interface).

Every check compares the engine against an independent oracle (Python integers,
hashlib, a textbook affine curve implementation) and prints PASS/FAIL. Negative
controls confirm the comparisons can fail. Needs the LAB sun60i-ce build with
/sys/kernel/debug/sun60i-ce-lab/raw.
"""
import hashlib, os, statistics, sys, time
from celab import run, selftest, TLR_ASYM, TLR_HASH
import ecc

rnd = lambda n: int.from_bytes(os.urandom(n), "big")
LE = lambda x, W: x.to_bytes(W, "little")
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print("%-4s %s %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)


def asym(method, op, words, blob, outbytes):
    t = time.perf_counter()
    # asym_ctl: operand width in 32-bit words, op number from bit 16.
    r = run(TLR_ASYM, comm=(1 << 31) | method, asym=words | (op << 16),
            data_len=len(blob), sg=[(0, 0, len(blob), 2, 0, outbytes)], fill={0: blob})
    return r, r.slots[2], time.perf_counter() - t


def rsa(op, ops, W):
    r, o, dt = asym(0x20, op, W // 4, b"".join(LE(x, W) for x in ops), W)
    return r, int.from_bytes(o[:W], "little"), o[W:W + 16] == b"\xa5" * 16, dt


def ecop(c, op, ops, outw):
    B = c["bytes"]
    r, o, dt = asym(0x21, op, B // 4, b"".join(LE(x, B) for x in ops), outw * B)
    return r, [int.from_bytes(o[i * B:(i + 1) * B], "little") for i in range(outw)], dt


print("== positive control ==")
check("AES-128 FIPS-197 vector through the raw path", selftest())

print("== RSA (method 0x20), operands e|n|m little-endian, width in 32-bit words ==")
trials = int(sys.argv[1]) if len(sys.argv) > 1 else 10
for bits in (256, 512, 1024, 2048, 3072, 4096):
    W, bad, worst = bits // 8, 0, 0
    for i in range(trials):
        n = rnd(W) | (1 << (bits - 1)) | 1
        e = 65537 if i % 2 == 0 else rnd(W) % n
        m = rnd(W) % n
        r, got, tail, dt = rsa(0, [e, n, m], W)
        worst = max(worst, dt)
        bad += not (r.ok() and got == pow(m, e, n) and tail)
    check("modexp %d-bit x%d (half e=65537, half full-size e)" % (bits, trials), bad == 0,
          "worst %.1f ms" % (worst * 1e3))
W = 128
n = rnd(W) | (1 << 1023) | 1
m, e = rnd(W) % n, rnd(W) % n
check("negative control: corrupted n is detected", rsa(0, [e, n ^ 0x80, m], W)[1] != pow(m, e, n))
short = rnd(W - 5) | 1 | (1 << (8 * (W - 5) - 1))
check("modexp with n shorter than the width", rsa(0, [e, short, m % short], W)[1] == pow(m % short, e, short))
check("modexp with m >= n is reduced", rsa(0, [e, n, n + 5], W)[1] == pow(n + 5, e, n))
check("modexp e=0 -> 1, e=1 -> m", rsa(0, [0, n, m], W)[1] == 1 and rsa(0, [1, n, m], W)[1] == m)
ne = (rnd(W) | (1 << 1023)) & ~1
r, got, _, _ = rsa(0, [e, ne, m % ne], W)
check("even modulus gives a WRONG result with no error (driver must reject)",
      r.ok() and got != pow(m % ne, e, ne), repr(r))
a, b = rnd(W) % n, rnd(W) % n
check("op1 modular add, operands n|a|b", rsa(1, [n, a, b], W)[1] == (a + b) % n)
check("op2 modular sub (a-b), operands n|a|b", rsa(2, [n, a, b], W)[1] == (a - b) % n)
check("op3 modular mul, operands n|a|b", rsa(3, [n, a, b], W)[1] == (a * b) % n)
W = 256
n = rnd(W) | (1 << 2047) | 1
m = rnd(W) % n
tm = {}
for name, ee in (("weight 2", (1 << 2047) | 1), ("weight 2048", (1 << 2048) - 1), ("e=65537", 65537)):
    tm[name] = statistics.median(rsa(0, [ee, n, m], W)[3] for _ in range(7)) * 1e3
print("     2048-bit modexp median ms: %s" % ", ".join("%s %.1f" % kv for kv in tm.items()))
check("timing depends on exponent Hamming weight (not constant time)",
      tm["weight 2048"] > 1.5 * tm["weight 2"])

print("== ECC (method 0x21), little-endian field elements, width in 32-bit words ==")
for cn in ("p192", "p256", "p384"):
    c = ecc.CURVES[cn]
    G, bad = (c["gx"], c["gy"]), 0
    for i in range(trials):
        k = rnd(c["bytes"]) % c["n"]
        P = G if i % 2 == 0 else ecc.mul(rnd(c["bytes"]) % c["n"], G, c)
        r, out, dt = ecop(c, 2, [c["p"], k, c["a"], P[0], P[1]], 2)
        bad += not (r.ok() and tuple(out) == ecc.mul(k, P, c))
    check("%s op2 point multiply p|k|a|x|y x%d" % (cn, trials), bad == 0)
    r, out, _ = ecop(c, 2, [c["p"], c["n"], c["a"], G[0], G[1]], 2)
    check("%s k=n (point at infinity) returns (0,0) with no flag" % cn, r.ok() and out == [0, 0])
c = ecc.CURVES["p256"]
G = (c["gx"], c["gy"])
P, Q = ecc.mul(rnd(32) % c["n"], G, c), ecc.mul(rnd(32) % c["n"], G, c)
check("p256 op0 point add p|x1|y1|x2|y2", tuple(ecop(c, 0, [c["p"], P[0], P[1], Q[0], Q[1]], 2)[1]) == ecc.add(P, Q, c))
check("p256 op1 point double p|a|x|y", tuple(ecop(c, 1, [c["p"], c["a"], P[0], P[1]], 2)[1]) == ecc.add(P, P, c))
ok1 = ecop(c, 3, [c["p"], c["a"], P[0], P[1], c["b"]], 1)[1][0]
ok0 = ecop(c, 3, [c["p"], c["a"], P[0], (P[1] + 1) % c["p"], c["b"]], 1)[1][0]
check("p256 op3 on-curve check p|a|x|y|b: valid=1 per word, invalid=0",
      ok1 == sum(1 << (32 * i) for i in range(8)) and ok0 == 0)
k = 12345678901234567
check("negative control: wrong curve a is detected",
      tuple(ecop(c, 2, [c["p"], k, c["a"] ^ 2, G[0], G[1]], 2)[1]) != ecc.mul(k, G, c))
lo, hi = (1 << 255) | 1, ((1 << 256) - 1) % c["n"]
tl = statistics.median(ecop(c, 2, [c["p"], lo, c["a"], G[0], G[1]], 2)[2] for _ in range(9)) * 1e3
th = statistics.median(ecop(c, 2, [c["p"], hi, c["a"], G[0], G[1]], 2)[2] for _ in range(9)) * 1e3
print("     p256 point multiply median ms: low-weight k %.2f, high-weight k %.2f" % (tl, th))
check("ECC point-multiply timing depends on scalar weight (not constant time)", th > 1.1 * tl)

print("== PRNG (hash/RNG task, method 1, SHA-1) ==")


def prng(seed, sizes, reset=True):
    outs = []
    for i, nb in enumerate(sizes):
        # One task per request. Only the first one resets the engine (0x100).
        r = run(TLR_HASH, comm=(1 << 12) | (1 << 16), ctl2=(1 << 8) | 1, kind=1, key=0,
                sg=[(0, 0, 0, 2, 0, nb)], fill={0: seed},
                prefill=0xa5 | (0x100 if reset and i == 0 else 0))
        outs.append(r.slots[2][:nb])
    return outs


seed = bytes(range(1, 21))
s1, s2 = prng(seed, [100]), prng(seed, [100])
check("PRNG is deterministic after an engine reset (same seed, same history)", s1 == s2)
check("PRNG first 20 bytes = SHA-1(seed)", s1[0][:20] == hashlib.sha1(seed).digest())
z = prng(bytes(20), [20])[0]
check("PRNG first 20 bytes = SHA-1(seed) for the zero seed", z == hashlib.sha1(bytes(20)).digest())
check("PRNG 1-byte requests return consecutive bytes of block 0",
      b"".join(prng(seed, [1, 1, 1])) == hashlib.sha1(seed).digest()[:3])
split = prng(seed, [20, 20])
check("PRNG split 20+20 output differs from one 40-byte request (call boundaries change the stream)",
      split[1] != s1[0][20:40])
print("     PRNG block 1 for seed 01..14: %s (update rule not identified)" % s1[0][20:40].hex())

print("== TRNG reset behaviour (control for the PRNG finding) ==")
tr = [run(TLR_HASH, comm=(1 << 12) | (1 << 16), ctl2=(2 << 8) | 3, kind=1,
          sg=[(0, 0, 0, 2, 0, 32)], prefill=0x1a5).slots[2][:32] for _ in range(3)]
check("TRNG output differs across engine resets", len(set(tr)) == 3)

print("== DRBG (method 3) ==")
wrote = 0
for h in (1, 3):
    for sub in ((2 << 16) | (1 << 28), 0):
        for srcl in (0, 32):
            r = run(TLR_HASH, comm=(1 << 12) | (1 << 16), ctl2=(3 << 8) | h | sub, kind=1, key=0, iv=1,
                    data_len=srcl, sg=[(3, 0, srcl, 2, 0, 64)],
                    fill={0: bytes(32), 1: bytes(32), 3: bytes(32)}, prefill=0x1a5)
            wrote += r.slots[2][:64] != b"\xa5" * 64
print("     DRBG configurations writing output: %d of 8" % wrote)

print("== positive control after all tests ==")
check("AES-128 FIPS-197 vector through the raw path", selftest())
print("RESULT fails=%d" % fails)
