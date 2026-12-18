# A733 crypto engine: asymmetric unit, PRNG and DRBG (measured spec)

Follow-up to the [crypto engine records](2026-12-13-crypto-engine.md). The
`sun60i-ce` driver covers the symmetric ciphers, hashes and TRNG. This record
characterises the rest of the engine from hardware measurements, so that a
decision about drivers rests on evidence. Status: **lab-measured** (SSH-only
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
- Invalid or random inputs can hang the unit until the driver's timeout path
  resets it.
- Timing, including about 1.7 ms of userspace raw-path overhead:
  - P-256 multiply: low-weight scalar 4.87 ms, high-weight 5.94 ms. **Not
    constant time.**
  - Medians: P-192 about 4.2 ms, P-256 about 6.5 ms, P-384 about 14.7 ms.
- The kernel's software ECDH on the same CPU takes 3.2 / 7.6 / 17.6 ms for
  P-192 / P-256 / P-384. It uses a regularised scalar.
- Op 6 (the vendor tree's "sign") writes two field elements. None of the
  5,040 operand orders tried produced a valid signature:
  - the orders were `p` followed by every permutation of `a, n, Gx, Gy, d, k,
    e`;
  - each output was checked by an ECDSA verifier built from ops 0 and 2;
  - the verifier accepted a real signature and rejected a forged one.

  Sign and verify (op 7) remain **unmapped**.

## PRNG (hash/RNG task, method 1)

Settings: `main_cmd = (1 << 8) | 1`, `comm = BIT(12) | BIT(16)`, and a 20-byte
seed at the key address.

- Output is deterministic **only if the engine is reset just before the
  task**. Otherwise it depends on earlier engine activity.
- The first 20 bytes are SHA-1(seed) (full SHA-1 with padding). This was also
  confirmed for the zero seed.
- 1-byte requests return consecutive bytes of that first block.
- A 20 + 20 byte split differs from one 40-byte request.
- The rule for block 1 onwards was **not identified**. These candidates were
  tried and rejected:
  - FIPS 186-2 G and XKEY updates;
  - add, xor and sub of seed and output in both byte orders;
  - SHA-1 chaining;
  - `sha1(x0)`, `sha1(seed || x0)` and similar.
- Reference value: block 1 for seed `01..14` is
  `dc1ff045dd2eb9198b7a738929fd30016848c709`.
- Control: TRNG output (`main_cmd = (2 << 8) | 3`) differs across resets.

## DRBG (method 3)

144 configurations were tried, all completing with status 0 and **writing no
output**:
- hash 1 or 3;
- source length 0, 32 or 64;
- data-length-valid bit on or off;
- key/IV both present, key only, or neither;
- four sub-command patterns.

The DRBG's input format is unknown.

## Decisions

- **No RSA `akcipher`.** Public operations are about 70× slower than Python on
  the same CPU. Private operations leak the exponent through timing, and an
  even modulus fails silently.
- **No ECDH/ECDSA.** Scalar multiplication leaks the scalar through timing.
  At best it matches the kernel's constant-time software path, and signing is
  unmapped.
- **No PRNG or DRBG `rng`.** The PRNG stream is not reproducible across engine
  activity and its update rule is unknown, so it cannot be tested against a
  reference. The DRBG produced no output. The TRNG `hwrng` stays the only
  random source.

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

Logs (workspace `artifacts/logs/uart/`; SSH captures, despite the directory
name):
- `ce-asym-spec-20261218T205538.log`: `asymspec.py`, `RESULT fails=0`;
- `ce-hash-interference-20261218.log`.

Limits:
- Operand orders and ops are mapped only as far as listed.
- The timing figures include Python and debugfs overhead.
- Nothing here establishes the security properties of the TRNG.
