# A733 crypto engine HMAC (via the hmac template) — 2026-12-13

## Summary

- `hmac(md5)`, `hmac(sha1)`, `hmac(sha224)`, `hmac(sha256)`, `hmac(sha384)`
  and `hmac(sha512)` now run on the engine. They are instances of the kernel's
  `hmac` template over the engine hashes (`hmac(<alg>-sun60i-ce)`, priority
  400). Status: **hardware-tested** with the kernel's full self-tests and an
  in-kernel cross-check against the software HMAC implementations.
- The engine's own HMAC mode, which the vendor tree uses for SHA-1/SHA-256
  only, is **not** used. The template covers all six hashes and needs no
  undocumented task bits.
- Still not implemented: GCM, CTS/OFB/CFB, DES/SM4, DRBG/PRNG, RSA/ECC.

## What changed in the driver

- `export`/`import` now use the same format as the software library
  contexts (`md5_ctx`, `sha1_ctx`, `__sha256_ctx`, `__sha512_ctx`: state
  words, a block-aligned byte count, the partial block, and a trailing
  partial-length byte). `export_core`/`import_core` are provided. Before
  this change the driver had a private format and no core export, so the
  `hmac` template refused the engine hashes, and requests with virtual
  addresses could not be handed to the software fallback.
- The engine's chaining state (written by non-final packets) holds
  **big-endian words for SHA-1/SHA-2 and little-endian words for MD5**. This
  was established on the board by moving states between the engine and
  software in both directions. As a negative control, a lab build with the
  SHA-256 order deliberately reversed was rejected by the kernel self-test
  for `sha224`/`sha256`, so the test can fail.
- The request size is now declared statically in `cra_reqsize`. The `hmac`
  template sizes its own requests from that value. With the old runtime-only
  `crypto_ahash_set_reqsize()` the instances failed to allocate (`-EINVAL`,
  seen as a self-test failure with a `WARNING` from `testmgr`).
- The defconfig enables `CRYPTO_HMAC`.

## Hardware trial

| Item | Value |
|---|---|
| Kernel commit | `d66af9dfe`, fast-forwarded into `debug/a733-v7.2.9` |
| Release | `7.2.9-a733-trial-20261213T170026-00058-gd66af9dfeb1e` |
| Image | `e8073d2d9bd48b3b1c5832f90844df131e96935e9eb70d0d91c5e151f8ae3343` |
| Board DTB | `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23` |
| `sun60i-ce.ko` (installed, stripped) | `5eb4bee45956fb4d0d8ab201c5cbff29d7a3d6db9e1de97cc9cde4f25af85033` |
| Test | `tools/a733-ce-test/cetest.c` (`9038e5fa…`), `trngtest.py` |
| Boot ID | `f8807b5c-1c0f-4502-84c1-96f4c138b8b2` (second boot, driver autoloaded) |
| Log | workspace `artifacts/logs/uart/hmac-trial-20261213T170512.log` |

The rollback pair was the promoted XTS trial `…00057-g6d9afe507501`. Root UUID
`6d825ed9…` was verified. `/boot` Image and DTB equal the table (promoted).

Results:

- The boot log shows `alg: full crypto tests enabled`. The eleven engine
  algorithms pass their self-tests.
- After the soaks, on the same boot, `/proc/crypto` lists the six
  `hmac(<alg>-sun60i-ce)` instances at priority 400 with
  `selftest : passed`. Those self-tests ran when `cetest` first allocated
  them. No `alg:` failures and no warnings appeared.
- Three cross-check runs of 4,094 cases each gave **0 failures**: the default
  run, one with 4 threads and `trngtest.py` running concurrently (all of its
  statistics were in range), and one with `align=1`.
- The new hash cases move partial states engine→software and
  software→engine at prefix lengths of 0, 1, block−1, block, block+1, 2 and
  3 blocks, 1,000, 32,768 and 40,000 bytes. They compare the exported bytes
  and the core state. HMAC cases use key lengths 0…299 (including exactly
  one block and over one block, which is hashed) and data up to 64 KiB, as
  a single digest or as init/update/finup.
- No failed systemd units.

## Limits

Only the exact artifacts above were tested. Evidence is SSH-only (no UART
adapter on the host). HMAC performance was not measured. The template hashes
the key pads in software (`setkey` runs on the fallback) and imports the
result into the engine.
