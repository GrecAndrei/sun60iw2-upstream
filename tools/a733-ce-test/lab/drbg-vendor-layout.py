import itertools
from celab import run, TLR_HASH
E = bytes(range(0x10, 0x10 + 64)); N = bytes(range(0x50, 0x60)); PS = bytes(range(0x70, 0x80)); AD = bytes(range(0x90, 0xa0))
tot = wrote = 0
for h, elen, nlen, plen, alen, dl, comm_x in itertools.product((1, 2, 3, 4, 5), (16, 32), (0, 16), (0, 16), (0, 16), (0, 1), (0, 1 << 13)):
    sg = [(3, 0, elen, 2, 0, 64), (4, 0, nlen, 0, 0, 0), (5, 0, plen, 0, 0, 0), (6, 0, alen, 0, 0, 0)]
    r = run(TLR_HASH, comm=(1 << 12) | (1 << 16) | comm_x, ctl2=(3 << 8) | h | (2 << 16) | (1 << 28), kind=1,
            data_len=(elen + nlen + plen + alen) if dl else 0, sg=sg,
            fill={3: E, 4: N, 5: PS, 6: AD}, prefill=0x1a5)
    tot += 1
    o = r.slots[2][:64]
    if o != b"\xa5" * 64 or not r.ok():
        wrote += o != b"\xa5" * 64
        if wrote < 30: print("h=%d e=%d n=%d p=%d a=%d dl=%d cx=%#x %r out=%s" % (h, elen, nlen, plen, alen, dl, comm_x, r, o[:24].hex()))
print("grid %d wrote %d" % (tot, wrote))
