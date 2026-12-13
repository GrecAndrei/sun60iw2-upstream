# A733 crypto engine: SM4 CTR

Follow-up to the [SM4 record](2026-12-13-crypto-sm4.md), which left `ctr(sm4)`
out because registering it made the self-tests of every algorithm fail.

## Result

`ctr(sm4)` (`ctr-sm4-sun60i-ce`, priority 300, any length) now runs on the
engine. Status: **hardware-tested** (SSH-only evidence, no UART adapter on the
host).

## What was found

- SM4 CTR is method 3, symmetric mode 2, with the same counter-size field as
  AES. A lab probe compared the engine against the kernel's `ctr(sm4)` for
  counters that carry out of 8, 16, 32, 64 and 128 bits. Field value 0 matches
  only without a carry out of the low byte, 1 up to 16 bits, 2 up to 32 bits,
  and 3 (the full 128-bit big-endian counter the crypto API expects) matches
  every case. The driver uses 3. An earlier probe that used one fixed IV had
  suggested other field values were wrong; it simply never exercised a carry.
- After any SM4 CTR operation the engine's output path is left one 16-byte
  block out of step: every later operation (AES or SM4) returns a stale block
  first (the IV, then the expected data shifted by one block). Asserting and
  deasserting the engine reset after the operation clears it: AES-ECB, SM4-ECB
  and a second SM4-CTR all matched the reference afterwards. The driver resets
  after each successful SM4 CTR operation.
- The same reset is not needed after AES CTR.

## Evidence

Release `7.2.9-a733-trial-20261213T184238-00062-g0dc6b3e03064`
(kernel-tree commit `0dc6b3e03`), boot id
`8bb3efd3-4d39-4244-b2a2-8d18833a7f0c`, root UUID
`6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`.

| Artifact | SHA-256 |
|---|---|
| `/boot/Image` (equals the built Image) | `ec80c098ae00c54e081467444ef0edc71a264b0220ce12adf453e8e331d128bc` |
| DTB | `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23` |
| `sun60i-ce.ko` | `6cb4a47aa6f07ef5322294b1ee43c9740facbf20d1802c03834650f9dca967ad` |

- `/proc/crypto`: `ctr-sm4-sun60i-ce` selftest **passed**, alongside all other
  engine algorithms (full self-tests enabled).
- `cetest`: three soaks of 7,899 cases each, 0 failures. The new section runs
  `ctr(sm4)` on the engine against the generic implementation for 14 lengths
  (1 to 65,536 bytes, partial blocks included), varying scatterlist splits,
  in-place and out-of-place, with counters near 64- and 128-bit carries. After
  each case it runs an `ecb(aes)` case on the same engine, which is what would
  expose the stale-block state.
- Negative control: with the reset disabled in a lab build, the self-tests of
  `cbc(sm4)`, `cbc(aes)` and `ecb(aes)` fail again.
- TRNG statistics were in range during the concurrent soak; no failed units,
  no BUG/WARN/Oops in the health check.
- Log: `artifacts/logs/uart/sm4ctr-trial-20261213T185706.log` (workspace, not in
  git).

An earlier `cetest` crash during this work was a bug in the new test section
(an uninitialized tfm pointer, then an oversized stack frame from inlining),
not in the driver.

## Limits

Throughput was not measured. The root cause of the stale block is not known;
the reset is an empirically validated workaround. A reset costs engine state,
so SM4 CTR requests are serialized by the existing engine lock. OFB/CFB remain
unavailable because the kernel has no such algorithms.
