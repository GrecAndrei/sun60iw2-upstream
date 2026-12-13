# A733 crypto engine TRNG (hwrng) — 2026-12-13

## Summary

- `sun60i-ce` registers the engine's true random generator as a `hwrng`
  device (`4603000.crypto-trng`). Status: **hardware-tested for function and
  basic sanity only**. Entropy quality is **not characterised**: the hwrng is
  registered with quality 0, so the kernel does not credit it to the entropy
  pool.
- Not implemented: the engine's PRNG/DRBG modes and HMAC. See the
  [AES record](2026-12-13-crypto-engine.md) and [hash record](2026-12-13-crypto-hash.md).

## How it works

A hash-class task (`CE_TLR` bit 10) whose `main_cmd` selects the TRNG method
(`2 << 8`) with SHA-256 (`3`) as the conditioning hash, last-packet and
interrupt flags set, no source and one destination of N bytes. The engine
returns whole 32-byte blocks, so reads are rounded up to 32 bytes (at most
4 KiB per task) and the surplus is discarded and wiped. The vendor source was
used only for the method encoding; the task itself was tried on the board.
A mutex now serialises the TRNG, cipher and hash paths because they share the
single task buffer; the TRNG was soaked concurrently with the AES and hash
cross-check to confirm no corruption or timeouts.

## Hardware trial

| Item | Value |
|---|---|
| Kernel commits | `0438e1c94` (TRNG), `c576213d7` (defconfig `HW_RANDOM`); fast-forwarded into `debug/a733-v7.2.9` |
| Release | `7.2.9-a733-trial-20261213T161337-00055-gc576213d773c` |
| Image | `0318b2a6972f278a4b35e399f7a8653402a336881b53c899800ce9116a841749` |
| Board DTB | `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23` |
| `sun60i-ce.ko` (installed, stripped) | `3d11edaee5c75ac99fd91ca9b06e715bb623ef2f3da9b98e01da96d923ef848b` |
| Test | `tools/a733-ce-test/trngtest.py`, plus `cetest` (3,314 AES+hash cases) |
| Boot ID | `534a4b4f-f437-4705-82d7-ceb3868ccbf5` |
| Log | workspace `artifacts/logs/uart/trng-trial-20261213T161706.log` |

Rollback was the promoted `…00053-g6782911ee0ca` pair; root UUID `6d825ed9…`
verified; `/boot` Image and DTB equal the table (trial promoted).

Results (1 MiB per run, two runs, one alone and one during the soak):

- Reads of 1…10,000 bytes return 1…N bytes; no EOF or timeout.
- Monobit z of 0.24 and −0.38; byte chi-square 235.5 and 245.0 (255 d.o.f.);
  lag-1 serial correlation 0.0006 and 0.0000; **no repeated** 32-byte block in
  32,768 blocks per run. An earlier lab build gave z = −2.20, still in range.
- The concurrent `cetest` run reported 3,314 cases, 0 failures.
- No failed systemd units.

## Limits

- These statistics catch a stuck, repeating or heavily biased source. They do
  not show the source is a good entropy source, and no NIST SP 800-90B or
  health-test evidence was collected. Do not rely on it for cryptographic
  keys until that is done.
- Throughput is roughly 200 KB/s by a rough timing (1 MiB in about 5 s); not
  benchmarked.
- The vendor image may enable a double-entropy-source bit in the low-power
  control register; this driver does not touch it.
- Only the exact artifacts above were tested; evidence is SSH-only (no UART
  adapter on the host).
