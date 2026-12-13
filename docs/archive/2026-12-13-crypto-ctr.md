# A733 crypto engine AES-CTR — 2026-12-13

## Summary

- `sun60i-ce` registers `ctr(aes)` (driver `ctr-aes-sun60i-ce`, block size 1,
  chunk size 16, 128/192/256-bit keys, any request length). Status:
  **hardware-tested** with an in-kernel hardware-versus-software cross-check.
- Still not implemented: XTS, GCM, CTS/OFB/CFB, DES/SM4, HMAC, DRBG, RSA/ECC.

## Finding: the counter comes from the IV address

The vendor source puts the counter at the task's separate counter address.
The first build did that. `/proc/crypto` reported `selftest : passed`, but
the self-tests were not compiled in (see the correction below), and the cross-check against software failed for **all 840
CTR cases** (the log is kept as evidence:
`artifacts/logs/uart/ctr-trial-20261213T162258.log`, release
`…00056-gf612f6693d23`). Decrypting the hardware keystream with the key showed
that the engine had used an **all-zero counter**, ignoring both the supplied
value and the counter address. Pointing the task's **IV address** at the
counter fixed every case, with or without also filling the counter address, so
the driver uses only the IV address. This follows the observed behaviour of
this board, not the vendor source.

The random-IV cross-check is what caught it. An earlier version of this record
said the self-test had passed with the wrong counter; it had not run at all.

## Driver behaviour

The engine takes whole blocks, so each request is copied into a zero-padded
bounce buffer, encrypted, and only the requested bytes are copied back. The
128-bit counter size is set in the task, and the caller's IV is advanced in
software by the number of blocks used, so chained requests continue correctly.
Throughput was not measured; the bounce copy costs performance.

## Hardware trial

| Item | Value |
|---|---|
| Kernel commit | `fdf9af64c`, fast-forwarded into `debug/a733-v7.2.9` |
| Release | `7.2.9-a733-trial-20261213T162526-00056-gfdf9af64ce7e` |
| Image | `20c689f545bba1aa1c7f423b4d00a4293308b4f8b2df3241b84465c9757c44f0` |
| Board DTB | `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23` |
| `sun60i-ce.ko` (installed, stripped) | `6bddf28f4407ae4174da0d9a22957e66353ae94476852be3a1832891ffc1cb7d` |
| Test | `tools/a733-ce-test/cetest.c` (`f7b560b7…`) |
| Boot ID | `eb2fce0f-1c70-415e-a9af-53b259aee86f` |
| Log | workspace `artifacts/logs/uart/ctr-trial-final-20261213T162856.log` |

Rollback was the promoted `…00056-gf612f6693d23` pair (which contains the
broken counter handling, but boots); root UUID `6d825ed9…` verified; `/boot`
Image and DTB equal the table (promoted).

Results: `selftest : passed` is printed but is not evidence (not compiled
in); two runs of 2,954 cases
(AES-ECB/CBC, 840 CTR cases and the hashes), **0 failures**, the second with
the TRNG test running concurrently. CTR cases cover lengths 1…65,537 bytes and
random lengths to 20,000, split and in-place scatterlists, 128/192/256-bit
keys, and counters set close to a 64-bit and a 128-bit carry (the caller's IV
after the request is compared too). No failed systemd units.

## Limits

Only the exact artifacts above were tested; evidence is SSH-only (no UART
adapter on the host).

**Correction (2026-12-13, [XTS record](2026-12-13-crypto-xts.md)):** `CONFIG_CRYPTO_SELFTESTS` was not enabled on this trial, so `selftest : passed` here means no self-test ran; it is not evidence. Only the cross-check below is. The real self-tests for these algorithms first ran and passed on `7.2.9-a733-trial-20261213T164548-00057-g6d9afe507501`.
