#!/usr/bin/env python3
"""A733 CE ECC ops 4-7 and SM2 (method 0x22) checks (LAB raw interface).

Every result is compared with an independent oracle (ecc.py affine curves,
Python integers). Documented hazards are checked as measured facts, so a
change in behaviour shows up as FAIL. Operands and results are little-endian,
one operand per slot of the curve width.

ECC (method 0x21):
  op 4  k, p, a, Gx, Gy, Qx, Qy, m       -> C1x, C1y, m*x(kQ) mod p
  op 5  d, p, a, C1x, C1y, c            -> c / x(d*C1) mod p
  op 6  k, p, a, Gx, Gy, n, d, e        -> r = x(kG) mod n, s = k^-1(e + r d) mod n
  op 7  n, s, e, r, p, a, Gx, Gy, Qx, Qy, n, r -> 1 per 32-bit word if valid
SM2 (method 0x22):
  op 0  k, p, a, Gx, Gy, h, PBx, PBy    -> kG, kPB, flag (1 per word if h*PB = O)
  op 1  p, a, Gx, Gy, -, -, k           -> kG, 0
  op 2  k, p, a, Gx, Gy, e, n, d        -> r = (e + x(kG)) mod n, s = (1+d)^-1 (k - r d) mod n, 0
  op 3  p, r, s, a, Gx, Gy, p, Qx, Qy, n, e, r -> 2 per word if valid
  op 4  n, x1, rA, dA, h, p, a, RBx, RBy, -, PBx, PBy -> U, flag (2 per word if U = O)
"""
import os, statistics, time
from celab import run, selftest, TLR_ASYM
import ecc

SM2 = dict(p=0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00000000FFFFFFFFFFFFFFFF,
           a=0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00000000FFFFFFFFFFFFFFFC,
           b=0x28E9FA9E9D9F5E344D5A9E4BCF6509A7F39789F515AB8F92DDBCBD414D940E93,
           n=0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFF7203DF6B21C6052B53BBF40939D54123,
           gx=0x32C4AE2C1F1981195F9904466A39C9948FE30BBFF2660BE1715A4589334C74C7,
           gy=0xBC3736A2F4F6779C59BDCEE36B692153D0A9877CC62A474002DF32E52139F0A0, bytes=32)
BP256 = dict(p=0xA9FB57DBA1EEA9BC3E660A909D838D726E3BF623D52620282013481D1F6E5377,
             a=0x7D5A0975FC2C3057EEF67530417AFFE7FB8055C126DC5C6CE94A4B44F330B5D9,
             b=0x26DC5C6CE94A4B44F330B5D9BBD77CBF958416295CF7E1CE6BCCDC18FF8C07B6,
             gx=0x8BD2AEB9CB7E57CB2C4B482FFC81B7AFB9DE27E1E3BD23C23A4453BD9ACE3262,
             gy=0x547EF835C3DAC4FD97F8461A14611DC9C27745132DED8E545C1D54C72F046997,
             n=0xA9FB57DBA1EEA9BC3E660A909D838D718C397AA3B561A6F7901E0E82974856A7, bytes=32)
CURVES = dict(ecc.CURVES, sm2=SM2, bp256=BP256)
for _c in (SM2, BP256):
    assert ecc.on_curve((_c["gx"], _c["gy"]), _c) and ecc.mul(_c["n"], (_c["gx"], _c["gy"]), _c) is None
TRIALS = 8
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print("%-4s %s %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)


def hw(c, method, op, ops, outw):
    """Run one asymmetric task; the destination must be exactly outw slots."""
    B = c["bytes"]
    blob = b"".join((x % (1 << (8 * B))).to_bytes(B, "little") for x in ops)
    t = time.perf_counter()
    # asym_ctl: operand width in 32-bit words, op number from bit 16.
    r = run(TLR_ASYM, comm=(1 << 31) | method, asym=(B // 4) | (op << 16), data_len=len(blob),
            sg=[(0, 0, len(blob), 2, 0, outw * B)], fill={0: blob})
    o = r.slots[2]
    return r.ret, [int.from_bytes(o[i * B:(i + 1) * B], "little") for i in range(outw)], time.perf_counter() - t


def words(v, B, val):
    return v == int.from_bytes(val.to_bytes(4, "little") * (B // 4), "little")


def rnd(c):
    return int.from_bytes(os.urandom(c["bytes"]), "big") % c["n"]


def G(c):
    return (c["gx"], c["gy"])


def ecdsa_ok(c, Q, e, r, s):
    n = c["n"]
    if not (0 < r < n and 0 < s < n):
        return False
    w = pow(s, -1, n)
    X = ecc.add(ecc.mul(e * w % n, G(c), c), ecc.mul(r * w % n, Q, c), c)
    return X is not None and X[0] % n == r


def ecdsa_verify_hw(c, Q, e, r, s):
    n, g = c["n"], G(c)
    ret, (v,), _ = hw(c, 0x21, 7, [n, s, e, r, c["p"], c["a"], g[0], g[1], Q[0], Q[1], n, r], 1)
    return "TO" if ret else ("accept" if words(v, c["bytes"], 1) else ("reject" if v == 0 else hex(v)))


def sm2_verify_hw(c, Q, e, r, s):
    g = G(c)
    ret, (v,), _ = hw(c, 0x22, 3, [c["p"], r, s, c["a"], g[0], g[1], c["p"], Q[0], Q[1], c["n"], e, r], 1)
    if ret:
        return "TO"
    return "accept" if words(v, c["bytes"], 2) else ("reject" if v == 0 else ("one" if words(v, c["bytes"], 1) else hex(v)))


def sm2_ok(c, Q, e, r, s):
    n = c["n"]
    if not (0 < r < n and 0 < s < n) or (r + s) % n == 0:
        return False
    X = ecc.add(ecc.mul(s, G(c), c), ecc.mul((r + s) % n, Q, c), c)
    return X is not None and (e + X[0]) % n == r


def sm2_sign(c, d, e, k):
    n = c["n"]
    r = (e + ecc.mul(k, G(c), c)[0]) % n
    return r, pow(1 + d, -1, n) * (k - r * d) % n


print("== positive control ==")
check("AES-128 FIPS-197 vector through the raw path", selftest())

print("== ECC op 6 (ECDSA sign) and op 7 (ECDSA verify) ==")
for cn in ("p192", "p256", "p384"):
    c = CURVES[cn]; n, g = c["n"], G(c)
    exact = vok = acc = forged = zero = rand = 0
    for _ in range(TRIALS):
        d, k, e = rnd(c), rnd(c), rnd(c)
        Q = ecc.mul(d, g, c)
        ret, (r, s), _ = hw(c, 0x21, 6, [k, c["p"], c["a"], g[0], g[1], n, d, e], 2)
        R = ecc.mul(k, g, c)
        exact += ret == 0 and (r, s) == (R[0] % n, pow(k, -1, n) * (e + R[0] % n * d) % n)
        vok += ecdsa_ok(c, Q, e, r, s)
        acc += ecdsa_verify_hw(c, Q, e, r, s) == "accept"
        forged += sum(ecdsa_verify_hw(c, *a) == "accept" for a in (
            (Q, e, r, (s + 1) % n), (Q, (e + 1) % n, r, s), (Q, e, (r + 1) % n, s), (ecc.mul(2, Q, c), e, r, s)))
        zero += ecdsa_verify_hw(c, Q, e, 0, 0) == "accept"
        rand += ecdsa_verify_hw(c, Q, e, rnd(c), rnd(c)) == "accept"
    check("%s op 6 output equals the ECDSA formula" % cn, exact == TRIALS, "%d/%d" % (exact, TRIALS))
    check("%s op 6 signatures pass the independent verifier" % cn, vok == TRIALS, "%d/%d" % (vok, TRIALS))
    check("%s op 7 accepts valid signatures" % cn, acc == TRIALS, "%d/%d" % (acc, TRIALS))
    check("%s op 7 rejects forgeries (s+1, e+1, r+1, wrong key)" % cn, forged == 0, "accepted %d/%d" % (forged, 4 * TRIALS))
    check("%s op 7 rejects random (r, s) (control)" % cn, rand == 0, "accepted %d/%d" % (rand, TRIALS))
    check("%s HAZARD: op 7 accepts (r, s) = (0, 0) for any message and key" % cn, zero == TRIALS, "accepted %d/%d" % (zero, TRIALS))
c = CURVES["p256"]; n, g = c["n"], G(c)
d, k, e = rnd(c), rnd(c), rnd(c)
Q = ecc.mul(d, g, c)
x = n
while True:                     # base point whose x is >= n: k = 1 gives r = x mod n
    rhs = (x ** 3 + c["a"] * x + c["b"]) % c["p"]
    y = pow(rhs, (c["p"] + 1) // 4, c["p"])
    if y * y % c["p"] == rhs:
        break
    x += 1
ret, (r1, _), _ = hw(c, 0x21, 6, [1, c["p"], c["a"], x, y, n, d, e], 2)
check("op 6 reduces r = x(kG) mod n (slot 5 is the modulus)", r1 == x % n and r1 != x)
ret, out, _ = hw(c, 0x21, 6, [0, c["p"], c["a"], g[0], g[1], n, d, e], 2)
check("op 6 with k = 0 returns (0, 0) without an error", ret == 0 and out == [0, 0])
r0, s0 = hw(c, 0x21, 6, [k, c["p"], c["a"], g[0], g[1], n, d, e], 2)[1]
check("op 6 does not reduce e: e + n gives a different s", hw(c, 0x21, 6, [k, c["p"], c["a"], g[0], g[1], n, d, e + n], 2)[1] != [r0, s0])
check("op 7 malleable s -> n - s is accepted (valid ECDSA)", ecdsa_verify_hw(c, Q, e, r0, n - s0) == "accept")
check("op 7 rejects non-canonical r + n", ecdsa_verify_hw(c, Q, e, r0 + n, s0) == "reject")
tm = lambda kv: statistics.median(hw(c, 0x21, 6, [kv, c["p"], c["a"], g[0], g[1], n, d, e], 2)[2] for _ in range(15)) * 1e3
lo, hi = tm((1 << 255) | 1), tm(((1 << 256) - 1 - (1 << 200)) % n)
check("HAZARD: op 6 run time depends on the nonce weight (not constant time)", hi - lo > 0.5,
      "low-weight %.2f ms, high-weight %.2f ms" % (lo, hi))

print("== ECC op 4 (EC ElGamal encrypt) and op 5 (decrypt) ==")
for cn in ("p192", "p256", "p384"):
    c = CURVES[cn]; n, p, g = c["n"], c["p"], G(c)
    enc = dec = wrong = 0
    for _ in range(TRIALS):
        d, k, m = rnd(c), rnd(c), rnd(c) % p
        Q = ecc.mul(d, g, c)
        ret, (cx, cy, ct), _ = hw(c, 0x21, 4, [k, p, c["a"], g[0], g[1], Q[0], Q[1], m], 3)
        C1, S = ecc.mul(k, g, c), ecc.mul(k, Q, c)
        enc += ret == 0 and (cx, cy, ct) == (C1[0], C1[1], m * S[0] % p)
        dec += hw(c, 0x21, 5, [d, p, c["a"], cx, cy, ct], 1)[1] == [m]
        wrong += hw(c, 0x21, 5, [(d + 1) % n, p, c["a"], cx, cy, ct], 1)[1] == [m]
    check("%s op 4 equals C1 = kG, c = m * x(kQ) mod p" % cn, enc == TRIALS, "%d/%d" % (enc, TRIALS))
    check("%s op 5 recovers m from op 4 output" % cn, dec == TRIALS, "%d/%d" % (dec, TRIALS))
    check("%s op 5 with the wrong key does not recover m (control)" % cn, wrong == 0, "%d/%d" % (wrong, TRIALS))

print("== SM2 (method 0x22) ==")
for cn in ("sm2", "p256", "bp256"):
    c = CURVES[cn]; n, p, g = c["n"], c["p"], G(c)
    T = {}
    def tally(key, v):
        T.setdefault(key, []).append(v)
    for _ in range(3 * TRIALS):
        d, k, e = rnd(c), rnd(c), rnd(c)
        Q = ecc.mul(d, g, c)
        r, s = sm2_sign(c, d, e, k)
        tally("valid r+s<n" if r + s < n else "valid r+s>=n", sm2_verify_hw(c, Q, e, r, s))
        tally("forged", sm2_verify_hw(c, Q, e, r, (s + 1) % n))
        tally("zero", sm2_verify_hw(c, Q, e, 0, 0))
    acc = lambda key: T.get(key, []).count("accept")
    check("%s op 3 accepts valid signatures with r + s < n" % cn, acc("valid r+s<n") == len(T["valid r+s<n"]),
          "%d/%d" % (acc("valid r+s<n"), len(T["valid r+s<n"])))
    check("%s HAZARD: op 3 rejects valid signatures with r + s >= n" % cn,
          acc("valid r+s>=n") == 0 and len(T.get("valid r+s>=n", [])) > 0,
          "accepted %d/%d" % (acc("valid r+s>=n"), len(T.get("valid r+s>=n", []))))
    check("%s op 3 rejects forgeries (s+1)" % cn, acc("forged") == 0, "accepted %d/%d" % (acc("forged"), len(T["forged"])))
    check("%s op 3 returns 1 per word (not the accept value 2) for (0, 0)" % cn,
          all(v == "one" for v in T["zero"]), str(sorted(set(T["zero"]))))
    # SM2 x-bar width: w = ceil(ceil(log2 n) / 2) - 1 (2026-12-18 record).
    w = (n.bit_length() + 1) // 2 - 1
    xbar = lambda xx: (1 << w) + (xx & ((1 << w) - 1))
    m1 = m0 = kx = agree = sg = sgv = sgw = 0
    for _ in range(TRIALS):
        k, d, dA, rA, dB, rB = (rnd(c) for _ in range(6))
        P = ecc.mul(d, g, c)
        kG = ecc.mul(k, g, c)
        e = rnd(c)
        ret, out, _ = hw(c, 0x22, 2, [k, p, c["a"], g[0], g[1], e, n, d], 3)
        sg += ret == 0 and out == list(sm2_sign(c, d, e, k)) + [0]
        sgv += sm2_ok(c, P, e, out[0], out[1])
        sgw += sm2_ok(c, P, (e + 1) % n, out[0], out[1])
        m1 += hw(c, 0x22, 1, [p, c["a"], g[0], g[1], 0x55, 0x55, k], 3)[1] == [kG[0], kG[1], 0]
        ret, out, _ = hw(c, 0x22, 0, [k, p, c["a"], g[0], g[1], 1, P[0], P[1]], 5)
        kP = ecc.mul(k, P, c)
        m0 += ret == 0 and out == [kG[0], kG[1], kP[0], kP[1], 0]
        RA, RB, PA, PB = (ecc.mul(v, g, c) for v in (rA, rB, dA, dB))
        U = ecc.mul((dA + xbar(RA[0]) * rA) % n, ecc.add(PB, ecc.mul(xbar(RB[0]), RB, c), c), c)
        ret, outA, _ = hw(c, 0x22, 4, [n, RA[0], rA, dA, 1, p, c["a"], RB[0], RB[1], 0, PB[0], PB[1]], 3)
        ret2, outB, _ = hw(c, 0x22, 4, [n, RB[0], rB, dB, 1, p, c["a"], RA[0], RA[1], 0, PA[0], PA[1]], 3)
        kx += ret == 0 and outA == [U[0], U[1], 0]
        agree += outA[:2] == outB[:2]
    check("%s op 2 equals the SM2 signature formula" % cn, sg == TRIALS, "%d/%d" % (sg, TRIALS))
    check("%s op 2 signatures pass an independent SM2 verifier" % cn, sgv == TRIALS, "%d/%d" % (sgv, TRIALS))
    check("%s op 2 signatures fail for another message (control)" % cn, sgw == 0, "%d/%d" % (sgw, TRIALS))
    check("%s op 1 equals kG" % cn, m1 == TRIALS, "%d/%d" % (m1, TRIALS))
    check("%s op 0 equals C1 = kG and kPB, flag 0" % cn, m0 == TRIALS, "%d/%d" % (m0, TRIALS))
    check("%s op 4 equals key-exchange U = [tA](PB + [xbar(RB)]RB)" % cn, kx == TRIALS, "%d/%d" % (kx, TRIALS))
    check("%s op 4 initiator U equals responder V" % cn, agree == TRIALS, "%d/%d" % (agree, TRIALS))
c = SM2; g = G(c); P = ecc.mul(5, g, c)
d2, e2 = rnd(c), rnd(c)
tm2 = lambda kv: statistics.median(hw(c, 0x22, 2, [kv, c["p"], c["a"], g[0], g[1], e2, c["n"], d2], 3)[2] for _ in range(15)) * 1e3
lo, hi = tm2((1 << 255) | 1), tm2(((1 << 256) - 1 - (1 << 200)) % c["n"])
check("HAZARD: SM2 op 2 run time depends on the nonce weight", hi - lo > 0.5,
      "low-weight %.2f ms, high-weight %.2f ms" % (lo, hi))
out = hw(c, 0x22, 0, [7, c["p"], c["a"], g[0], g[1], c["n"], P[0], P[1]], 5)[1]
check("SM2 op 0 flag is 1 per word when h*PB = O (h = n)", words(out[4], 32, 1))
out = hw(c, 0x22, 4, [c["n"], 1, 0, 0, 1, c["p"], c["a"], g[0], g[1], 0, g[0], g[1]], 3)[1]
check("SM2 op 4 flag is 2 per word and U = (0, 0) when tA = 0", out[:2] == [0, 0] and words(out[2], 32, 2))
check("SM2 ops 5-7 are rejected at once (engine error 0x1 in dmesg)",
      all(hw(c, 0x22, op, [7, c["p"], c["a"], g[0], g[1], 1, P[0], P[1]], 5)[0] == -5 for op in (5, 6, 7)))

print("== harness rule ==")
c = SM2; g = G(c); P = ecc.mul(5, g, c)
# A destination one slot longer than the output stalls until the driver times out.
ret = hw(c, 0x22, 0, [7, c["p"], c["a"], g[0], g[1], 1, P[0], P[1]], 6)[0]
check("valid SM2 op 0 with a destination one slot too long stalls (timeout)", ret == -110, "ret=%d" % ret)
check("AES-128 FIPS-197 vector after the run (engine still healthy)", selftest())
print("RESULT fails=%d" % fails)
