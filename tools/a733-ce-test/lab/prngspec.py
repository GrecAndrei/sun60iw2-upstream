#!/usr/bin/env python3
"""A733 CE PRNG model check (LAB raw interface).

Model under test, built from measurements:
  * The engine keeps a 20-byte state S, cleared by an engine reset.
  * A task starts with x = SHA-1(seed XOR S), seed = 20 bytes at the key address.
  * With the reload bit (main_cmd bit 31) and reload offset 0 (bits 30:16),
    every further block in the task is x = SHA-1(previous x).
  * After the task, S = the last 20-byte block produced.
The script predicts random multi-task sequences and compares them byte for
byte, with a negative-control model that ignores the state. It also shows
that the default mode equals reload offset 169 (scan with --scan).
"""
import hashlib, os, random, sys
from celab import run, TLR_HASH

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


class Model:
    def __init__(self, use_state=True):
        self.state, self.use_state = bytes(20), use_state

    def gen(self, n, seed):
        x = sha(xo(seed, self.state) if self.use_state else seed)
        out = [x]
        for _ in range(n // 20 - 1):
            x = sha(x)
            out.append(x)
        self.state = x
        return b"".join(out)


rng = random.Random(int.from_bytes(os.urandom(8), "big"))
total = good = ctrl = 0
for trial in range(60):
    reload = trial % 2 == 0
    m, mc = Model(), Model(use_state=False)
    for i in range(rng.randint(2, 6)):
        seed = os.urandom(20)
        n = 20 * rng.randint(1, 6) if reload else 20
        got = hw(n, seed, i == 0, RELOAD if reload else NORMAL)
        total += 1
        good += got == m.gen(n, seed)
        ctrl += got == mc.gen(n, seed)
check("model predicts every task output (random seeds, 20-120 B, normal + reload/offset 0)",
      good == total, "%d/%d" % (good, total))
check("negative control: model without state feedback fails after the first task",
      ctrl < total, "matched %d/%d (first tasks only expected)" % (ctrl, total))

S = bytes(range(1, 21))
normal = hw(100, S, True, NORMAL)
check("default mode equals reload offset 169 for 5 blocks",
      normal == hw(100, S, True, RELOAD | (169 << 16)))
check("default-mode block 1 is not SHA-1(block 0) (the offset-169 step is unidentified)",
      normal[20:40] != sha(normal[:20]))
check("request of 10 B (not a multiple of 20) writes nothing",
      hw(10, S, True, NORMAL) == b"\xa5" * 10)
if "--scan" in sys.argv:
    want = normal[20:40]
    hits = [o for o in range(1 << 15) if hw(40, S, True, RELOAD | (o << 16))[20:40] == want]
    check("only offset 169 of 0..32767 reproduces the default mode", hits == [169], str(hits))
print("RESULT fails=%d" % fails)
