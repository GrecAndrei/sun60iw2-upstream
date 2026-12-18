# A733 crypto engine: asymmetric unit, PRNG and DRBG (measured spec)

Follow-up to the [crypto engine records](2026-12-13-crypto-engine.md). The
`sun60i-ce` driver covers the symmetric ciphers, hashes and TRNG. This record
characterises the rest of the engine from hardware measurements, so that a
decision about drivers rests on evidence. Status: **lab-measured; every asymmetric op and the PRNG are mapped, the DRBG produces no output** (SSH-only
evidence, no UART adapter on the host). **No driver changes.**

## Sources and method

- No shipping vendor binary exercises these paths. `CONFIG_AW_CE_*` and
  `AW_TRNG` are unset in the vendor 1.0.6 (5.15) and 1.1.0 (6.6) kernels, and
  the U-Boot/boot0 images contain no engine RSA code. So there is no
  primary-evidence binary to trace.
- The vendor source tree (`bsp/drivers/ce/v5/`) was read only for hints:
  - method numbers 0x20 RSA, 0x21 ECC, 0x22 SM2;
  - task-lane bit 5;
  - PRNG method 1, DRBG method 3.

  Every hint was treated as unverified until measured. Some turned out to be
  wrong or incomplete (operand order, and op 6 below). No vendor code or APIs
  were copied.
- The vendor U-Boot source (`drivers/sunxi_crypto/sunxi_crypto_3.0.c`,
  `sunxi_ecc_format`) gave the ECDSA verify operand list. It was used the same
  way: as a hypothesis, tested on hardware (op 7 below).
- Probing used a lab-only debugfs node,
  [`tools/a733-ce-test/lab/`](../../tools/a733-ce-test/lab/README.md). It runs
  one caller-built task descriptor with every DMA address confined to
  driver-owned slots, under the driver lock.
- Every result was compared against an oracle that does not depend on the
  engine:
  - Python integers for RSA;
  - a textbook affine curve implementation for ECC;
  - `hashlib` for the PRNG.
- Negative controls confirm that each comparison can fail:
  - a corrupted modulus;
  - a wrong curve `a`;
  - a forged ECDSA signature fed to the verifier;
  - TRNG output across resets;
  - a FIPS-197 AES vector through the same raw path, before and after the run.

## Asymmetric unit

Common rules:
- Task lane bit 5. `comm_ctl = BIT(31) | method`.
- `asym_ctl = width | op << 16`, where `width` is the operand width in
  **32-bit words**. Width in bytes, in bits, or in bits/4 makes the task time
  out.
- All operands and results are **little-endian**, each padded to the width.
- Operands are concatenated in the source, either as one contiguous buffer or
  in separate scatter entries. `data_len` is the total input length.

### RSA / modular arithmetic (method 0x20)

| op | Inputs (in order) | Output |
|---|---|---|
| 0 | `e`, `n`, `m` | `m^e mod n` |
| 1 | `n`, `a`, `b` | `(a + b) mod n` |
| 2 | `n`, `a`, `b` | `(a - b) mod n` |
| 3 | `n`, `a`, `b` | `(a * b) mod n` |

- Correct for 256 to 4096 bits, with both e = 65537 and full-size exponents:
  - the evidence run: 60 cases;
  - earlier sweeps: 160 cases.
- These edge cases behave correctly:
  - `n` shorter than the width;
  - `m ≥ n`, which is reduced;
  - e = 0 gives 1;
  - e = 1 gives `m`.
- **An even modulus returns a wrong result with no error.** The task status
  and error register are both 0. Any user would have to reject even moduli
  itself.
- Timing (2048-bit, median of 7):
  - exponent weight 2: 45.3 ms;
  - weight 2048: 88.4 ms;
  - e = 65537: 45.2 ms.

  The unit scans the full width with square-and-multiply, and its run time
  depends on the exponent's Hamming weight. **It is not constant time.**
  - 4096-bit worst case: 515 ms.
  - Python on the board's Cortex-A55 for comparison: a 2048-bit public op
    takes 0.64 ms and a private op 92 ms.

### ECC (method 0x21)

| op | Inputs (in order) | Output |
|---|---|---|
| 0 | `p`, `x1`, `y1`, `x2`, `y2` | point add (x, y) |
| 1 | `p`, `a`, `x`, `y` | point double (x, y) |
| 2 | `p`, `k`, `a`, `x`, `y` | scalar multiply k·P (x, y) |
| 3 | `p`, `a`, `x`, `y`, `b` | on-curve check: 1 in every 32-bit word if valid, 0 if not |

- Op 2 is correct on P-192, P-256 and P-384, with random scalars and random
  base points.
- Scalars 1, 2 and n−1 are correct.
- k = n (the point at infinity) returns (0, 0) with no flag.
- **The destination length must equal the op's output size exactly.** A
  destination one slot longer stalls even a valid task until the driver's
  timeout resets the engine. A shorter one ends with an error. Some earlier
  "invalid inputs hang" results were this harness effect. Genuinely invalid
  inputs can still hang the unit.
- Timing, including about 1.7 ms of userspace raw-path overhead:
  - P-256 multiply: low-weight scalar 4.87 ms, high-weight 5.94 ms. **Not
    constant time.**
  - Medians: P-192 about 4.2 ms, P-256 about 6.5 ms, P-384 about 14.7 ms.
- The kernel's software ECDH on the same CPU takes 3.2 / 7.6 / 17.6 ms for
  P-192 / P-256 / P-384. It uses a regularised scalar.

Ops 4 to 7, measured on P-192, P-256 and P-384 (`eccsm2spec.py`):

| op | Inputs (in order) | Output |
|---|---|---|
| 4 | `k, p, a, Gx, Gy, Qx, Qy, m` | EC ElGamal (Menezes–Vanstone) encrypt: `C1 = k·G` (x, y), then `c = m · x(k·Q) mod p` |
| 5 | `d, p, a, C1x, C1y, c` | decrypt: `m = c / x(d·C1) mod p` |
| 6 | `k, p, a, Gx, Gy, n, d, e` | ECDSA sign: `r = x(k·G) mod n`, `s = k⁻¹(e + r·d) mod n` |
| 7 | `n, s, e, r, p, a, Gx, Gy, Qx, Qy, n, r` | ECDSA verify: 1 in every 32-bit word if valid, 0 if not |

- Op 4 matched the formula in 24/24 cases. Op 5 recovered `m` from the
  hardware op 4 output in 24/24 cases, and a wrong key never did.
- Op 6 matched the formula in 24/24 cases, and an independent ECDSA verifier
  accepted every signature. The earlier 5,040-order search failed because op 6
  takes `n` as well as `p`, which the search did not include.
  - Slot 5 is the reduction modulus for `r`. A base point with x ≥ n gives
    `r = x mod n`.
  - **`e` is not reduced.** `e + n` gives a different `s`, so callers must
    reduce the digest first.
  - k = 0 returns (0, 0) with no error.
  - **The run time leaks the nonce weight**: 3.7 ms for a low-weight `k`
    vs 4.8 ms for a high-weight one (P-256, median of 15). A nonce leak of this
    kind is enough for lattice key recovery, so op 6 must not sign with a real
    key.
- Op 7 accepted 24/24 valid signatures and rejected 96/96 forgeries
  (s+1, e+1, r+1, wrong key) and 24/24 random `(r, s)`.
  - It also rejected `r + n`, `s + n`, `e + n`, an off-curve `Q` and a wrong
    `r` in either `r` slot. It accepts the malleable `n − s`, as ECDSA allows.
  - The second `n` (slot 10) has no measured effect. Slot 0 is the one used.
  - **It accepts `(r, s) = (0, 0)` for any message and any key** (24/24 in the
    evidence run, 30/30 earlier). Zero `r` with random `s`, random `r` with
    zero `s`, and random `(r, s)` are all rejected. This is the same flaw class
    as CVE-2022-21449. The vendor U-Boot rejects all-zero `r`/`s` in software
    before it calls the engine. Any user would have to do the same.
  - Run time about 11.6 ms, independent of the scalar slots.

### SM2 (method 0x22)

The unit is generic over the curve: the same ops work on SM2, P-256 and
brainpoolP256r1 when that curve's parameters are passed.

| op | Inputs (in order) | Output |
|---|---|---|
| 0 | `k, p, a, Gx, Gy, h, PBx, PBy` | SM2 encrypt core: `C1 = k·G`, `k·PB`, then a flag word: 1 in every 32-bit word if `h·PB` is the point at infinity |
| 1 | `p, a, Gx, Gy, –, –, k` | `k·G` and a zero word (slots 4 and 5 ignored) |
| 2 | `k, p, a, Gx, Gy, e, n, d` | SM2 sign: `r = (e + x(k·G)) mod n`, `s = (1 + d)⁻¹(k − r·d) mod n`, then a zero word |
| 3 | `p, r, s, a, Gx, Gy, p, Qx, Qy, n, e, r` | SM2 verify: 2 in every 32-bit word if valid, 0 if not |
| 4 | `n, x1, rA, dA, h, p, a, RBx, RBy, –, PBx, PBy` | SM2 key exchange: `U = [h·tA](PB + [x̄(RB)]RB)` with `tA = dA + x̄(x1)·rA mod n`, then a flag word (2 per word if U is infinity) |

`x̄(x) = 2^w + (x mod 2^w)` with `w = ⌈⌈log2 n⌉/2⌉ − 1` (127 for 256-bit `n`), as
in GB/T 32918.3.

- Ops 0, 1 and 4 matched their oracles in 8/8 cases on each of the three
  curves. For op 4, the initiator's `U` equals the responder's `V`, so it
  produces a working shared point. The KDF and hash steps stay in software.
- Op 0 needs exactly 8 inputs and 5 outputs. Op 4 needs 12 inputs and 3
  outputs. Other sizes end with engine error 0x31.
- Op 3 matched in the vendor tree's layout, which also says the success value
  is 2.
  - **It rejects every valid signature with `r + s ≥ n`**, about half of all
    signatures.
    - SM2, P-256 and P-192: 0 of 64 such signatures accepted, against 74 of 74
      with `r + s < n`.
    - brainpoolP256r1: `n ≤ r + s < 2^256` was accepted 0/16, `r + s < n`
      35/35, `r + s ≥ 2^256` 0/9. ECDSA op 7 on the same curve passed 10/10.
    - The evidence run repeats this on three curves (0/36 vs 36/36).

    The unit apparently computes `t = r + s` without reducing it mod n. Feeding
    a pre-reduced or wrapped `t`, or `r − n`, did not work around it. So op 3
    cannot be used as an SM2 verifier.
  - It rejects forgeries (s+1, 0/72), `t = 0`, a non-canonical `r + n` and
    mismatched `r` slots.
  - `(0, 0)` returns 1 in every word, a third value that is neither accept nor
    reject.
  - Its run time depends on the weight of `s`: 8.4 vs 10.0 ms.
- Op 2 matched the SM2 signature formula in 24/24 cases on the three curves.
  An independent SM2 verifier accepted every signature and rejected each one
  for a different message. It needs exactly 8 inputs and 3 outputs. Its run
  time depends on the nonce weight (5.2 vs 6.2 ms), the same leak as ECDSA op 6.
  The signer does not retry when `r = 0` or `r + k = n`, as the standard
  requires; that is left to the caller.
  - An earlier search missed op 2 because it never tried 8 inputs, and because
    a stray lab process left running on the board kept submitting tasks that
    timed out during the later probes. Results from that window were discarded
    and remeasured after a module reload.
- Ops 5 to 7 are rejected at once with engine error 0x1, so they do not
  exist.

## PRNG (hash/RNG task, method 1)

Settings: `main_cmd = (1 << 8) | 1` (SHA-1, method 1), `comm = BIT(12) | BIT(16)`,
and a 20-byte seed at the key address. The IV address, the bytes after the
seed, `data_len`, DLAV and the destination contents have no effect. The engine
never writes anything back to the key or IV.

Measured model (`prngspec.py`):

- The engine holds a 20-byte state `S` and a 15-bit register `R`. An engine
  reset sets `S = 0` and `R = 169`.
- `R` is a Fibonacci LFSR with feedback `x^15 + x^14 + 1` (period 32767):
  `R' = ((R << 1) & 0x7fff) | (((R >> 14) ^ (R >> 13)) & 1)`. It is clocked
  160 times per 20-byte block. The 160 feedback bits, packed LSB first into 20
  bytes, form that block's mask `M`.
- Main-command bit 31 ("reload") loads `R` from bits 30:16 when the task
  starts. Without it, `R` continues from where the previous task left it.
- A task producing `N` blocks computes:
  - `x0 = SHA-1(seed XOR S)`;
  - `x_j = SHA-1(x_(j-1) XOR M_(j-1))`, where `M_(j-1)` is the mask clocked out
    during block `j−1`, starting from `R` at task start.
- After the task, `S` = the last block, and `R` has advanced 160 clocks per
  block produced.
- That explains the earlier observations:
  - the default mode equals reload with offset 169 only right after a reset,
    because 169 is the reset value of `R`;
  - offset 0 is the LFSR's fixed point, so its mask is zero and the chain is
    `x_j = SHA-1(x_(j-1))`;
  - "depends on engine history" is `S` and `R`.
- Requests must be a multiple of 20 bytes. A 10-byte request times out and
  writes nothing.

The model reproduced the hardware byte for byte:
- 246 of 246 task outputs in random sequences, 221 of them multi-block, with
  random seeds, random reload offsets, default-mode tasks continuing `R`, and
  AES self-tests interleaved;
- the first five blocks after a reset for every one of the 32768 reload
  offsets (`--scan`).

Negative controls, each of which had to fail and did:
- no mask: 18/246;
- 159 clocks per block instead of 160: 25/246;
- no state feedback: 60/246.

So the PRNG is fully specified. All of its output follows from the seed and
two small registers that start from fixed values. With a known seed it is
completely predictable. The LFSR mask adds no secret: it is a fixed 32767-step
sequence. It is a deterministic expander, not a source of randomness.

## DRBG (method 3)

464 configurations were tried, all completing with status 0 and **writing no
output**. Both grids were re-run on 2026-12-19 on a freshly reloaded module with
nothing else using the engine, with the same result. They covered two layouts:
- the 144-entry grid: hash 1 or 3, source length 0/32/64, DLAV, key/IV
  combinations, four sub-command patterns;
- 320 entries in the vendor tree's layout: entropy, nonce, personalization
  and additional input in source entries 0 to 3, sub-command
  `2 << 16 | BIT(28)`, hashes 1 to 5, with and without `data_len`/DLAV.

The vendor tree enables its DRBG only for `sun50iw10` (CE v3.2), not for this
engine generation. That is consistent with the hardware result: the DRBG is
very probably not implemented here.

## Decisions

- **No RSA `akcipher`.** Public operations are about 70× slower than Python on
  the same CPU. Private operations leak the exponent through timing, and an
  even modulus fails silently.
- **No ECDH/ECDSA/SM2.** The ops are now mapped, but they are not safe:
  - scalar multiplication, ECDSA signing and SM2 signing leak the scalar or
    nonce through timing;
  - ECDSA verify accepts `(0, 0)` for any message;
  - SM2 verify rejects about half of all valid signatures;
  - at best they match the kernel's constant-time software paths.
  A verify-only use would need software pre-checks (`0 < r, s < n`) and would
  gain nothing over software. Ops 4/5 (EC ElGamal) have no kernel consumer.
- **No PRNG or DRBG `rng`.** The PRNG is a deterministic SHA-1 chain with
  one shared state per engine, so any other engine user changes it. Its
  only other input is a 15-bit LFSR. The kernel already has better
  DRBGs in software. The DRBG produced no output. The TRNG `hwrng` stays the
  only random source.

## Hash interference check

During rapid lab reload loops, the kernel self-tests once reported "wrong
result" for all six engine hashes, and one cetest run reported an `md5`
length-0 case with -EIO. Both happened while lab PRNG/reset tasks were running
right after insmod. **Neither reproduced** in any of these runs:

- hash cross-check (`cetest hash=2 hiters=40`, 744 cases each), lab build:
  - twice with no load;
  - alongside a continuous `/dev/hwrng` read;
  - alongside 69,840 PRNG lab tasks;
  - alongside 11,555 PRNG tasks, each with an engine reset;
- 8 reload cycles with PRNG or reset+PRNG load started during the self-tests:
  0 `alg:` failures, 0 engine errors or timeouts.

The cause of the earlier failures is unexplained. It was seen only with the
lab node, which can submit arbitrary descriptors and resets.

The installed driver was then reloaded and passed:
- self-tests: 0 failures;
- full cetest: 7,899 cases, 0 failures;
- hash cross-check: 744 cases, 0 failures.

## Evidence

Release `7.2.9-a733-trial-20261213T184238-00062-g0dc6b3e03064`
(kernel-tree commit `0dc6b3e03`). Boot id
`5e235a26-6d77-481d-94f9-41886f3ee3db`. Root UUID
`6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`.

| Artifact | SHA-256 |
|---|---|
| `/boot/Image` | `ec80c098ae00c54e081467444ef0edc71a264b0220ce12adf453e8e331d128bc` |
| DTB (`/boot/dtb/allwinner/sun60i-a733-orangepi-4-pro.dtb`) | `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23` |
| Installed `sun60i-ce.ko` | `6cb4a47aa6f07ef5322294b1ee43c9740facbf20d1802c03834650f9dca967ad` |
| Lab `sun60i-ce.ko` | `715952f46d531c98027506d1be268670c93f872e7abe9ce1b35214a44eb77af4` |
| `sun60i-ce-lab.c` | `41be81ea80a08c31bc9d629969d35fa3c542364a5dc02e25105ab6258c47ad8a` |
| `asymspec.py` | `3d0b28510e2946567b294cda427007e9df863ab51b64871ecf55761220344bf7` |
| `prngspec.py` | `cf6085588cedabd61aedbbdd83a44e059da3cd85ff89cf4921dda4858a92e94a` |
| `eccsm2spec.py` | `57f2b882d04308f5fc1f0ba7d9e5a9393401db26cae958db4acd876892a3bea5` |
| `ecc.py` | `afd730f88b5c86a4c1fc6e35eba2efc4f8ebf3300c83601bb37d32b58de34d86` |
| `celab.py` | `43bb447189734bb4394a383b81c16a6259e976ea61262a4206f88696a240b6b2` |

Logs (workspace `artifacts/logs/uart/`; SSH captures, despite the directory
name):
- `ce-asym-spec-20261218T205538.log`: `asymspec.py`, `RESULT fails=0`;
- `ce-hash-interference-20261218.log`;
- `ce-prng-model-20261218T232715.log`: the earlier state-only `prngspec.py`
  (superseded);
- `ce-prng-lfsr-20261218T214559.log`: the LFSR `prngspec.py --scan`,
  `RESULT fails=0`;
- `ce-eccsm2-spec-20261219T002932.log`: `eccsm2spec.py` before SM2 op 2,
  68 checks, `RESULT fails=0`;
- `ce-eccsm2-spec-20261219T005019.log`: the current `eccsm2spec.py`, 73
  checks, `RESULT fails=0`;
- `ce-drbg-recheck-20261219T005034.log`: both DRBG grids, 0 of 464 wrote
  output.

After the runs the installed driver was reloaded: module hash as above, 19/19
self-tests passed (24/24 after the final reload), and `cetest hash=2
hiters=20` ran 594 cases with 0 failures.

Limits:
- Operand orders and ops are mapped only as far as listed. The DRBG is
  presumed absent, not proven absent.
- The timing figures include Python and debugfs overhead.
- Nothing here establishes the security properties of the TRNG.
