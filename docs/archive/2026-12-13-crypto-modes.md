# A733 crypto engine: other AES chaining modes — 2026-12-13

## Summary

No driver change. A lab-only sweep of the symmetric control word's mode field
(0…15, with and without bit 4) ran 32 bytes of AES-128 data on the engine and
compared the output with `openssl enc` on the host. Evidence: workspace
`artifacts/logs/uart/aes-mode-sweep-20261213.log`, taken on release
`7.2.9-a733-trial-20261213T173219-00059-g97942c6e94af` with a lab-built
`sun60i-ce.ko` (not committed).

| Mode | Result |
|---|---|
| 0, 1, 2 | ECB, CBC, CTR (already used) |
| 3 | identical to CBC for two aligned blocks (possibly ciphertext stealing for odd lengths; not examined) |
| 4 | **OFB**: matches `openssl aes-128-ofb` byte for byte |
| 5 | **CFB with 1-bit feedback**: matches `openssl aes-128-cfb1` byte for byte |
| 6, 7, 8 | engine error (status 5), data unchanged; no 128-bit or 8-bit CFB found in this field |
| 9 | XTS-like on this unit (the XTS driver uses the separate RAES unit) |
| 10…15 | same output as mode 9; not examined |

## Why nothing was added

Linux 7.2.9 has no software `ofb` or `cfb` algorithms (`CONFIG_CRYPTO_OFB` and
`CRYPTO_CFB` no longer exist) and `testmgr` has no vectors for them. An engine
`ofb(aes)` was written and loaded as an experiment: the kernel answered "No
test for ofb(aes)" and reported `selftest : passed`, which is a vacuous pass of
the kind corrected in the earlier records, and nothing in the kernel consumes
it (AF_ALG cannot reach asynchronous algorithms). It was therefore not
committed. CTS needs no engine support because the kernel's `cts` template
runs on top of the engine's `cbc(aes)`.

## Limits

One key, one IV and one 32-byte message per mode; modes were identified by
exact output equality only. Mode 3 and modes 9…15 were not characterised.
