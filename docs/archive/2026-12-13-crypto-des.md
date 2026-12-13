# A733 crypto engine DES and 3DES — 2026-12-13

## Summary

- `ecb(des)`, `cbc(des)`, `ecb(des3_ede)` and `cbc(des3_ede)` now run on the
  engine's symmetric unit (priority 300). Status: **hardware-tested** with the
  kernel's full self-tests and an in-kernel cross-check against the generic
  software implementations.
- They use the AES task layout with the method field of `comm_ctl` set to 1
  (DES) or 2 (3DES), an 8-byte block and IV, and mode 0 (ECB) or 1 (CBC) in
  the symmetric control word. Keys are validated with the kernel's standard
  weak-key helpers.
- Still not implemented: CTS/OFB/CFB, SM4, DRBG/PRNG, RSA/ECC.

## How the method codes were found

A lab-only sweep ran the FIPS DES vector (key `133457799bbcdff1`, plaintext
`0123456789abcdef`, ciphertext `85e813540f0ab405`) with method codes 0…0x3f in
ECB and CBC. Method 1 and 2 reproduce the vector (method 2 does so only
because the unused key bytes were zero, which makes 3DES(K1,0,0) equal DES);
method 0 is AES, method 3 produced a different result, and 4…0x3f returned an
engine error with the data unchanged. The 3DES assignment was then settled by
the kernel's own 3DES vectors, not by the sweep. As a negative control, a
build with the 3DES method set to 3 fails the `ecb(des3_ede)` and
`cbc(des3_ede)` self-tests (`wrong result on test vector 0`), while the DES
algorithms still pass. The vendor 5.15 image has no sunxi crypto-engine
driver, so there is no vendor reference.

## Hardware trial

| Item | Value |
|---|---|
| Kernel commit | `7ec3c2dd5`, fast-forwarded into `debug/a733-v7.2.9` |
| Release | `7.2.9-a733-trial-20261213T174450-00060-g7ec3c2dd5cdf` |
| Image | `a46c02bd1c182ccc4dd7706af6691507454c50d1761e3e9842a4921d30ab0e94` |
| Board DTB | `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23` |
| `sun60i-ce.ko` (installed, stripped) | `85aba0a08592da2bc26fdc0d029f106e56f77ff2926bb88c5f94fb4f2ea8ce31` |
| Boot ID | `c3d5200f-2bfd-4b23-9be8-75eb53e4bd55` (second boot, driver autoloaded) |
| Log | workspace `artifacts/logs/uart/des-trial-20261213T174902.log` |

The rollback pair was the promoted GCM trial `…00059-g97942c6e94af`. Root UUID
`6d825ed9…` was verified; `/boot` Image and DTB equal the table (promoted).

- `/proc/crypto` shows `selftest : passed` for the four DES/3DES engine
  algorithms and all earlier engine algorithms, with
  `CRYPTO_SELFTESTS_FULL` enabled; no `alg:` failures.
- Three cross-check runs of 5,979 cases each gave **0 failures** (default;
  4 threads with `trngtest.py` concurrent, statistics in range; `align=1`).
  The DES cases cover lengths 8…65,536 (multiples of 8), split and in-place
  scatterlists, the output chaining IV on encrypt and decrypt, and a
  decrypt round trip.
- No failed systemd units.

## Limits

Only the exact artifacts above were tested; evidence is SSH-only (no UART
adapter on the host). Throughput was not measured. DES is weak and
included for completeness with the kernel's usual API.
