import itertools
from celab import run, TLR_HASH
K = bytes(range(0x40, 0x60)); IV = bytes(range(0x80, 0xa0)); S = bytes(range(0xc0, 0xe0))
tot = wrote = 0
for h, src, dlav, keyiv, sub in itertools.product((1, 3), (0, 32, 64), (0, 1), ("both", "key", "none"), ((2 << 16) | (1 << 28), 0, 1 << 28, 2 << 16)):
    comm = (1 << 12) | (1 << 16) | (dlav << 13)
    # 0xa5 marks output the engine did not write. 0x100 resets before the task.
    r = run(TLR_HASH, comm=comm, ctl2=(3 << 8) | h | sub, kind=1, key=0 if keyiv != "none" else -1, iv=1 if keyiv == "both" else -1,
            data_len=src, sg=[(3, 0, src, 2, 0, 64)], fill={0: K, 1: IV, 3: S}, prefill=0x1a5)
    tot += 1
    o = r.slots[2][:64]
    if o != b"\xa5" * 64 or not r.ok():
        wrote += o != b"\xa5" * 64
        print("h=%d src=%d dlav=%d keyiv=%s sub=%#x %r out=%s" % (h, src, dlav, keyiv, sub, r, o[:16].hex()))
print("DRBG grid: %d configs, %d wrote output" % (tot, wrote))
