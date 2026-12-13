# A733 crypto engine AES-GCM — 2026-12-13

## Summary

- `gcm(aes)` (`gcm-aes-sun60i-ce`, priority 300) now runs on the engine's
  symmetric unit: 128/192/256-bit keys, 96-bit IVs, tag sizes 4…16 bytes
  (the kernel's `crypto_gcm_check_authsize` set). Status: **hardware-tested**
  with the kernel's full self-tests and an in-kernel cross-check against the
  software GCM.
- Requests whose packed size would exceed 1 MiB use the software fallback
  (checked by a 1 MiB + 100 byte case).
- The RAES unit rejects GCM (error `0x31`); only the symmetric unit is used.
- Still not implemented: CTS/OFB/CFB, DES/SM4, DRBG/PRNG, RSA/ECC.

## How the engine takes GCM (found on the board, from known vectors)

- Source: one buffer holding IV (12 bytes), AAD, text, back to back. The
  destination is the text only. A destination longer than the text makes the
  tag land in memory but the engine never signals completion.
- The tag is returned in the counter area. On decrypt the expected tag is put
  in the IV area (+48) and the first counter word reads 1 on a match, 0 on a
  mismatch (the error register stays 0).
- IV bit length, AAD bit length and text bit length go in the task's
  `reserved[]` words and in the IV area. A `data_len` of 0 gives error `0x31`.
- **Alignment rule.** Completion and correctness depend on the AAD length, not
  on the text length or total size. With the AAD unpadded, a length grid
  (AAD 0,1,2,3,4,8,16,17,20 × text 0…32) completed and matched software only for
  AAD lengths that are multiples of 4; every odd AAD length with non-empty text
  timed out (`T`) or produced wrong output (`X`). Zero-padding the AAD to a
  4-byte boundary in the source (exact lengths still in the bit counts) made
  the whole grid match. As a negative control, padding the AAD to 16 bytes
  instead produced wrong output for every AAD length not already a multiple
  of 16, so the grid does distinguish layouts. The source length is also
  rounded up to a word. These are measured behaviours, not documented ones.
- The vendor 5.15 image has no sunxi crypto-engine driver (it uses software
  gcm), so there is no vendor reference for this unit mode.

## Hardware trial

| Item | Value |
|---|---|
| Kernel commit | `97942c6e9`, fast-forwarded into `debug/a733-v7.2.9` |
| Release | `7.2.9-a733-trial-20261213T173219-00059-g97942c6e94af` |
| Image | `96aa74c7486943ea1b5015e4633169d93b5dadcbefd1623576de980b221c7de6` |
| Board DTB | `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23` |
| `sun60i-ce.ko` (installed, stripped) | `2e1c73eebf1ae0d46494530fb00fb0fad30eafee17ca68036373271e985c8b7c` |
| Boot ID | `b9c1134e-1bcb-47bd-b87a-c2203480e399` (second boot, driver autoloaded) |
| Log | workspace `artifacts/logs/uart/gcm-trial-20261213T174006.log` |

The rollback pair was the promoted HMAC trial `…00058-gd66af9dfeb1e`. Root UUID
`6d825ed9…` was verified; `/boot` Image and DTB equal the table (promoted).

Results:

- `/proc/crypto` lists `gcm-aes-sun60i-ce` with `selftest : passed`, plus
  `gcm_base(ctr-aes-sun60i-ce,ghash-lib)`, and all earlier engine algorithms
  still pass. The kernel ran with `CRYPTO_SELFTESTS_FULL` (random vectors with
  odd AAD/text lengths, split scatterlists, unaligned keys and IVs). During
  development those same tests failed (`-ETIMEDOUT`) before the alignment
  rule above was found, so the test can fail.
- Three cross-check runs of 4,379 cases each gave **0 failures**: default;
  4 threads with `trngtest.py` concurrent (statistics in range); `align=1`.
  The GCM cases compare ciphertext and tag with software, decrypt the
  software output on the engine, and require `-EBADMSG` when the tag,
  ciphertext or AAD is tampered, across text 0…70,000 bytes, AAD
  0…256 bytes, tag sizes 4…16, all three key sizes, split scatterlists.
- No `alg:` failures or warnings; no failed systemd units.

## Limits

Only the exact artifacts above were tested; evidence is SSH-only (no UART
adapter on the host). Only 96-bit IVs are handled by the engine path (the
`gcm` template only accepts 12-byte IVs for `gcm(aes)`). Throughput was not
measured. RFC4106 and CCM are not provided.
