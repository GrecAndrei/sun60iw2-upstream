import os, sys, itertools, time
from celab import run, TLR_ASYM
import ecc
c = ecc.CURVES["p256"]; B = c["bytes"]; G = (c["gx"], c["gy"]); n = c["n"]; p = c["p"]
LE = lambda v: v.to_bytes(B, "little")
def hw(op, ops, outw):
    blob = b"".join(LE(x) for x in ops)
    r = run(TLR_ASYM, comm=(1 << 31) | 0x21, asym=(B // 4) | (op << 16), data_len=len(blob), sg=[(0, 0, len(blob), 2, 0, outw * B)], fill={0: blob})
    o = r.slots[2]; return r, [int.from_bytes(o[i * B:(i + 1) * B], "little") for i in range(outw)]
hmul = lambda k, P: tuple(hw(2, [p, k, c["a"], P[0], P[1]], 2)[1])
hadd = lambda P, Q: tuple(hw(0, [p, P[0], P[1], Q[0], Q[1]], 2)[1])
rk = lambda: int.from_bytes(os.urandom(B), "big") % n
d, k, e = rk(), rk(), rk(); Qp = ecc.mul(d, G, c)
def valid(r, s):
    if not (0 < r < n and 0 < s < n): return False
    w = pow(s, -1, n); X = hadd(hmul(e * w % n, G), hmul(r * w % n, Qp))
    return X[0] % n == r
# sanity: the oracle accepts a real signature and rejects a forged one
R = ecc.mul(k, G, c); r0 = R[0] % n; s0 = pow(k, -1, n) * (e + r0 * d) % n
print("oracle self-check: real=%s forged=%s" % (valid(r0, s0), valid(r0, (s0 + 1) % n)), flush=True)
vals = dict(p=p, a=c["a"], b=c["b"], n=n, gx=G[0], gy=G[1], d=d, k=k, e=e, qx=Qp[0], qy=Qp[1])
names = sys.argv[1].split(",") if len(sys.argv) > 1 else ["a", "n", "gx", "gy", "d", "k", "e"]
t0 = time.time(); hits = []; nondet = 0; tried = 0
for perm in itertools.permutations(names):
    perm = ("p",) + perm
    r1, (o1, o2) = hw(6, [vals[x] for x in perm], 2)
    tried += 1
    if valid(o1, o2) or valid(o2, o1):
        r2, out2 = hw(6, [vals[x] for x in perm], 2)
        det = out2 == [o1, o2]
        hits.append((" ".join(perm), "deterministic" if det else "varies", "uses-our-k" if (o1, o2) == (r0, s0) else "-"))
        print("VALID", hits[-1], flush=True)
print("tried=%d %.0fs hits=%d %s" % (tried, time.time() - t0, len(hits), hits[:12]), flush=True)
