#!/usr/bin/env python3
"""A733 CE PRNG model check (LAB raw interface).

Complete model, built from measurements:
  * The engine keeps a 20-byte state S and a 15-bit register R.
    An engine reset sets S = 0 and R = 169.
  * R is a Fibonacci LFSR with feedback bit = bit14 XOR bit13
    (x^15 + x^14 + 1, period 32767): R' = ((R << 1) & 0x7fff) | fb.
    It is clocked 160 times per 20-byte output block. The 160 feedback bits of
    one block, packed LSB-first into 20 bytes, form the mask M.
  * The reload bit (main_cmd bit 31) loads R with bits 30:16 at task start.
    Without it R continues from the previous task.
  * Block 0 of a task: x = SHA-1(seed XOR S), seed = 20 bytes at the key address.
    Block j >= 1: x = SHA-1(previous x XOR M_{j-1}), where M_{j-1} is the
    mask clocked out during block j-1 (starting from R at task start).
  * After the task, S = the last block. R has advanced 160 clocks per block.
  * Offset 0 is the LFSR's fixed point, so its mask is zero: x = SHA-1(x).
The script predicts random mixed default/reload multi-task sequences byte for
byte. It runs negative controls (no mask, a wrong clock count, no state
feedback) and checks every offset 0..32767 with --scan.
"""
import hashlib, os, random, sys
from celab import run, TLR_HASH, selftest

sha = lambda b: hashlib.sha1(b).digest()
xo = lambda a, b: bytes(p ^ q for p, q in zip(a, b))
NORMAL = (1 << 8) | 1
RELOAD = NORMAL | (1 << 31)
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print("%-4s %s %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)


def hw(n, seed, reset, ctl2):
    r = run(TLR_HASH, comm=(1 << 12) | (1 << 16), ctl2=ctl2, kind=1, key=0,
            sg=[(0, 0, 0, 2, 0, n)], fill={0: seed}, prefill=0xa5 | (0x100 if reset else 0))
    return r.slots[2][:n]


def lfsr_block(r, clocks=160):
    """Clock R 'clocks' times; return (new R, mask packed LSB-first)."""
    mask = bytearray(20)
    for i in range(clocks):
        r = ((r << 1) & 0x7fff) | (((r >> 14) ^ (r >> 13)) & 1)
        if i < 160:
            mask[i // 8] |= (r & 1) << (i % 8)
    return r, bytes(mask)


class Model:
    def __init__(self, use_mask=True, use_state=True, clocks=160):
        self.use_mask, self.use_state, self.clocks = use_mask, use_state, clocks
        self.reset()

    def reset(self):
        self.state, self.r = bytes(20), 169

    def gen(self, n, seed, reload=None):
        if reload is not None:
            self.r = reload
        x = sha(xo(seed, self.state) if self.use_state else seed)
        out = [x]
        for _ in range(n // 20 - 1):
            self.r, m = lfsr_block(self.r, self.clocks)
            x = sha(xo(x, m) if self.use_mask else x)
            out.append(x)
        # R advances 160 clocks per block, including the last block's.
        self.r, _ = lfsr_block(self.r, self.clocks)
        self.state = x
        return b"".join(out)


def ctl2_for(reload):
    return NORMAL if reload is None else RELOAD | (reload << 16)


rng = random.Random(int.from_bytes(os.urandom(8), "big"))
models = {"full": Model(), "no-mask": Model(use_mask=False),
          "159-clock": Model(clocks=159), "no-state": Model(use_state=False)}
score = dict.fromkeys(models, 0)
total = multi = 0
for trial in range(60):
    for m in models.values():
        m.reset()
    for i in range(rng.randint(2, 6)):
        seed = os.urandom(20)
        n = 20 * rng.randint(1, 10)
        reload = None if rng.random() < 0.5 else rng.choice([0, 1, 169, rng.randrange(1 << 15)])
        if trial % 10 == 9 and i == 1:
            selftest()          # unrelated AES task between PRNG tasks
        got = hw(n, seed, i == 0, ctl2_for(reload))
        total += 1
        multi += n > 20
        for k, m in models.items():
            score[k] += got == m.gen(n, seed, reload)
check("model predicts every task output (random seeds, 20-200 B, default + reload)",
      score["full"] == total, "%d/%d (%d multi-block)" % (score["full"], total, multi))
for k in ("no-mask", "159-clock", "no-state"):
    check("negative control '%s' fails" % k, score[k] < total, "matched %d/%d" % (score[k], total))

S = bytes(range(1, 21))
normal = hw(100, S, True, NORMAL)
check("default mode after reset equals reload offset 169 for 5 blocks",
      normal == hw(100, S, True, RELOAD | (169 << 16)))
check("request of 10 B (not a multiple of 20) writes nothing",
      hw(10, S, True, NORMAL) == b"\xa5" * 10)
if "--scan" in sys.argv:
    z, bad = bytes(20), []
    for o in range(1 << 15):
        m = Model()
        if hw(40, z, True, ctl2_for(o)) != m.gen(40, z, o):
            bad.append(o)
    check("every reload offset 0..32767 predicted (zero seed, 2 blocks)", not bad,
          "mismatches %d %s" % (len(bad), bad[:8]))
print("RESULT fails=%d" % fails)
