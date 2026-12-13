# A733 crypto engine AES-XTS and real self-tests — 2026-12-13

## Summary

- `sun60i-ce` registers `xts(aes)` (driver `xts-aes-sun60i-ce`, block size 16,
  XTS-AES-128/192/256 keys). Status: **hardware-tested** with the kernel's
  full self-tests and an in-kernel hardware-versus-software cross-check.
- The defconfig now builds the kernel crypto self-tests
  (`CRYPTO_SELFTESTS=y`, `CRYPTO_SELFTESTS_FULL=y`, which need `EXPERT=y`).
  **Before this, the self-tests were not compiled in**, so the
  `selftest : passed` lines in the earlier AES, hash and CTR records were not
  evidence. On this trial the real self-tests ran and passed for all eleven
  engine algorithms (see "Self-test correction" below).
- Still not implemented: GCM, CTS/OFB/CFB, DES/SM4, HMAC, DRBG, RSA/ECC.

## Findings

- XTS does **not** run on the unit used for ECB/CBC/CTR. With mode 9 on that
  unit (method 0, task-load bit 0) the output ignored the tweak and did not
  match XTS. It matches when the task uses method `0x30` and is started with
  task-load bit 15, with symmetric-control bit 12 (first block) set and the
  tweak at the task's IV address. With no flags, or with bit 13 alone, the
  output did not match. The reference was XTS computed on the host from
  AES-ECB (`openssl`), and then the kernel's software `xts(ecb(aes-lib))`.
- The driver sets bits 12 and 13 and sends each request as one task, so
  chaining across tasks was not needed or characterised.
- The first real self-test run failed on the 192-bit key vector
  (`setkey failed … klen=48 … -22`) because the driver only accepted 128 and
  256. Allowing 48-byte keys fixed it, and the 192-bit cases pass the self-test
  and cross-check. The earlier claim, in a lab-only commit message, that only
  128/256 were supported was corrected before merging.
- Lengths that are not a multiple of 16 need ciphertext stealing. They go to a
  software fallback (`CRYPTO_ALG_NEED_FALLBACK`). The cross-check includes
  such lengths, so the fallback path is tested, but it is software.

## Hardware trial

| Item | Value |
|---|---|
| Kernel commit | `9d7ed352e` (tree `8f4c887d…`), fast-forwarded into `debug/a733-v7.2.9` |
| Built from | `6d9afe507` — same tree; only the commit message was corrected afterwards |
| Release | `7.2.9-a733-trial-20261213T164548-00057-g6d9afe507501` |
| Image | `5901859fffa6e0b28c0a3297c109fbec404f386db4b90e889742cb76dabd7bc6` |
| Board DTB | `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23` |
| `sun60i-ce.ko` (installed, stripped) | `fb4b9fda89d641a4f876b1452ca533dcc837c3a6a7bffa6ff6713c6affc94844` |
| Test | `tools/a733-ce-test/cetest.c` (`e6c2ca03…`), `trngtest.py` |
| Boot ID | `1a362337-e1cb-48fb-b1c3-cafea1782fdd` (second boot, driver autoloaded) |
| Log | workspace `artifacts/logs/uart/xts-trial-20261213T165204.log` |

The rollback pair was the promoted `…00057-gcaa947ff2e37` lab trial. Root UUID
`6d825ed9…` was verified. `/boot` Image and DTB equal the table (promoted).

Results:

- The boot log shows `alg: full crypto tests enabled`.
- `/proc/crypto` reports `selftest : passed` for `ecb-`, `cbc-`, `ctr-` and
  `xts-aes-sun60i-ce`, for `md5`, `sha1`, `sha224`, `sha256`, `sha384` and
  `sha512-sun60i-ce`, and for the template instance `xts(ecb-aes-sun60i-ce)`.
- There are no `alg:` failures.
- Three cross-check runs of 3,614 cases each gave **0 failures**. The cases
  are AES-ECB/CBC, CTR, 660 XTS cases and the hashes. One run was the default,
  one used 4 threads with `trngtest.py` running concurrently (all of its
  statistics were in range), and one used `align=1`.
- The XTS cases use 32/48/64-byte keys, lengths from 16 to about 20,000
  bytes including non-multiples of 16, split and in-place scatterlists, and
  both directions.
- No failed systemd units.

The first attempt at this log on the first boot ran before the driver was
loaded: the module tree is installed after boot, so udev had not loaded it. A
reboot then autoloaded it. That attempt's log was discarded because it had no
results.

## Self-test correction

`CONFIG_CRYPTO_SELFTESTS` was unset in the earlier trials. Without it,
`/proc/crypto` still prints `selftest : passed`, but no vectors ran. The
AES (`2026-12-13-crypto-engine.md`), hash (`…-crypto-hash.md`) and CTR
(`…-crypto-ctr.md`) records cited that line, and the CTR record said the
self-test had "passed with the wrong counter". That statement is wrong: the
self-test never ran. The cross-check results in those records stand. The real
self-tests for those algorithms first ran, and passed, on the release above
(and on the lab release `…00057-gcaa947ff2e37` before it).

## Limits

Only the exact artifacts above were tested. Evidence is SSH-only (no UART
adapter on the host). Throughput was not measured. Each request is copied
through a bounce buffer.
