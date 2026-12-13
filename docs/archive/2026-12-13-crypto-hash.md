# A733 crypto engine hashes (MD5, SHA-1, SHA-224/256/384/512) — 2026-12-13

## Summary

- `sun60i-ce` now also registers asynchronous `ahash` implementations of
  `md5`, `sha1`, `sha224`, `sha256`, `sha384` and `sha512` (priority 300,
  driver names `<alg>-sun60i-ce`). Status: **hardware-tested** with an in-kernel hardware-versus-software cross-check.
- **Not implemented:** HMAC, SM3, SHA-3, other AES modes, DRBG, RSA/ECC (the
  TRNG came later; see [its record](2026-12-13-crypto-trng.md)).
  See [the AES record](2026-12-13-crypto-engine.md) for the engine background.

## How the hash task was worked out

The vendor 1.0.6 image drives the hash through the same engine with a task
descriptor that differs from the cipher one, selected by writing `CE_TLR`
bit 10 instead of bit 0. The vendor source was used only as a pointer; the
layout and flags below were fixed by running tasks and comparing against
software digests, not assumed.

- Descriptor: `comm_ctl`, `main_cmd` (method: MD5 0, SHA-1 1, SHA-224 2,
  SHA-256 3, SHA-384 4, SHA-512 5), 5-byte `data_len` in **bits**, key and IV
  addresses, one source/destination entry, and the **total message length in
  bits** in the last reserved words. The hardware pads the final packet.
- A single "last" packet (`comm_ctl` bit 12) hashes any length correctly:
  lengths 0..300 for SHA-224 and SHA-256 matched software byte for byte, and
  the six algorithms matched on a fixed message.
- A non-final packet (no bit 12) takes whole blocks and writes the chaining
  state (16/20/32/32/64/64 bytes for MD5…SHA-512). The next packet receives it
  through IV-in mode (`comm_ctl` bit 8) with the IV address set.
- Dead end, recorded for honesty: an earlier probe that also set bit 15 on
  non-final packets returned a state with an extra leading word and the last
  word missing, and the two-packet result mismatched for all six algorithms.
  A flag sweep (first/last packet flags 0/0x8000/0x1000/0x9000) showed that
  only "no bit 15 on the first packet, bit 12 on the last" works for all six.
  What bit 15 actually selects was **not determined**.

## Driver behaviour

- Whole blocks go to the engine as non-final packets; a tail is kept in a
  staging buffer (in the request state, so `export`/`import` work) and sent
  with the final packet. Data is copied through a 32 KiB DMA bounce buffer;
  requests larger than that are split into several packets.
- Hash tasks and AES tasks share the same flow and the single-threaded crypto
  engine, so they serialise.

## Hardware trial

| Item | Value |
|---|---|
| Kernel commits | `3bb1a624d` (hashes), `6782911ee` (defconfig); fast-forwarded into `debug/a733-v7.2.9` |
| Release | `7.2.9-a733-trial-20261213T160651-00053-g6782911ee0ca` |
| Image | `fa66ee3b032071e598952e1790aeb6acc3838ab72c5298b26a9d12fd4ab00ce5` |
| Board DTB | `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23` |
| `sun60i-ce.ko` (installed, stripped) | `29b64d343ec87d834b11d5e7c60ff864a441b5734561b6666da8c4fa2d8c4109` |
| Boot ID | `f7a24a07-f296-4ab3-a779-796443b38d60` |
| Log | workspace `artifacts/logs/uart/hash-trial-20261213T161044.log` |

Rollback was the previously promoted `…00051-gb694752efe65` pair; root UUID
`6d825ed9…` verified; `/boot` Image and DTB hashes equal the table, so the
trial was promoted.

Results:

- `/proc/crypto`: all six `*-sun60i-ce` entries, `async : yes`,
  `selftest : passed` (**not evidence**: the self-tests were not compiled in;
  see the correction below).
- `tools/a733-ce-test/cetest.c`, hash section, compared with the software
  shash of the same name: one run of 2,064 cases and a combined AES+hash run
  of 3,314 cases, **0 failures**. Hash cases cover boundary lengths
  (0, 1, 55, 56, 63–65, 111–129, 191/192, 4095/4096, 32767–32769, 65536,
  70000), one-shot `digest` and `init/update…/finup|final` with random chunking
  and an `export`/`import` round trip, plus random lengths up to 64 KiB.
- No failed systemd units.

## Limits

- Performance was not measured; the copy through the bounce buffer costs
  throughput.
- Only the exact artifacts above were tested. No UART adapter was present on
  the host; evidence is SSH-only.

**Correction (2026-12-13, [XTS record](2026-12-13-crypto-xts.md)):** `CONFIG_CRYPTO_SELFTESTS` was not enabled on this trial, so `selftest : passed` here means no self-test ran; it is not evidence. Only the cross-check below is. The real self-tests for these algorithms first ran and passed on `7.2.9-a733-trial-20261213T164548-00057-g6d9afe507501`.
