# A733 crypto engine (AES-ECB / AES-CBC) — 2026-12-13

## Summary

- New driver `sun60i-ce` (`drivers/crypto/allwinner/sun60i-ce/`) and binding
  `allwinner,sun60i-a733-crypto` for the engine at `0x04603000`. It is **not**
  compatible with mainline `sun8i-ce`: register map, task descriptor and
  windows differ. It registers `ecb(aes)` and `cbc(aes)` (128/192/256-bit
  keys) as asynchronous skciphers through a crypto engine.
- Status: AES-ECB and AES-CBC **hardware-tested** (an
  in-kernel hardware-versus-software cross-check). Hashes were added later
  (see [the hash record](2026-12-13-crypto-hash.md)). **Not implemented here:**
  HMAC, other AES modes (CTR is in [its own record](2026-12-13-crypto-ctr.md); XTS, GCM), DES/3DES/SM4, RSA/ECC, TRNG/DRBG, the
  secure window, and the low-power and key-ladder features.

## Evidence

- Vendor 1.0.6 DTB (`d49dfb0b…`): `ce@4603000`, `allwinner,sunxi-ce`, windows
  `0x4603000` and `0x4603800` (0xa0 each), SPI 168 and 169 (edge rising),
  `clock-frequency` 400 MHz, `bus_ce`/`ce_clk`/`mbus_ce`/`clk_src`/`ce_sys_clk`
  and one reset. The vendor driver uses only the first window and first IRQ.
- Vendor source (secondary): the `v5` engine, byte-address (40-bit) task
  descriptor, four flows. The descriptor layout was not trusted: it was
  confirmed by running the FIPS-197 AES-128 vector through a hand-built task
  and obtaining the exact ciphertext (`69c4e0d8…c55a`) from a destination
  buffer pre-filled with `0xa5`. `data_len` is in bytes.
- Live: engine version register `0x90` = `0x00300201`; module clock 400 MHz.

## Hardware trial

| Item | Value |
|---|---|
| Kernel commit | `b694752ef` (`feature/a733-crypto`, fast-forwarded into `debug/a733-v7.2.9`) |
| Release | `7.2.9-a733-trial-20261213T155422-00051-gb694752efe65` |
| Image | `5833e996253dcec282808a5b00bffc929bcd708a11ac09fd46c755d641531970` |
| Board DTB | `d7b13676ace47ef0f1ced56a38383b46b311dc2fccccf695a7f650287743ad23` |
| `sun60i-ce.ko` (installed, stripped) | `5066fda7224292cdd40f6294e0dd8c8e1044eae419e631de8b74957b34628b68` |
| Lab test | `tools/a733-ce-test/cetest.c` (`5ca80b08…974b72e`), module `f013349c…bda1150` |
| Log | workspace `artifacts/logs/uart/ce-trial-20261213T155636.log` |

Rollback was the previously promoted `…00050-g016af3e1c676` pair; root UUID
`6d825ed9…` verified; board `/boot` hashes equal the table. Boot ID
`465d278e-0c08-4e41-8be0-1b537e7a5f8a`.

Results:

- `/proc/crypto`: `cbc-aes-sun60i-ce` and `ecb-aes-sun60i-ce`, priority 300,
  `selftest : passed` (**not evidence**: the self-tests were not compiled in;
  see the correction below).
- In-kernel cross-check against software `aes-lib`: 1,250 cases per run, two
  runs (aligned and unaligned scatterlist chunking), **0 failures**. Cases:
  key sizes 128/192/256, sizes 16 B to 1 MiB, multi-segment source and
  destination (including more than 8 segments), in-place, decrypt round
  trips, CBC output-IV checks, and 4 concurrent threads.
- No failed systemd units; the OTA trial promoted on Wi-Fi health.

## Hardware quirk and driver limits

- **Multi-entry tasks are not used.** While developing the driver, a task
  whose scatter entries were split in two returned wrong data with no error
  status when the first entry was 16, 32, 80 or 96 bytes long; splits of 48,
  64 and every length from 112 to 4080 matched software. Each of those
  requests used 4096 bytes of ECB data with identical source and destination
  splits. The cause is not understood. The driver therefore maps a request
  directly only when source and destination are each one contiguous segment
  and bounces everything else through a temporary buffer. This map was
  observed on lab builds `…00048`/`…00050` and was not retained as a log; the
  final driver cannot reproduce it, because the `probe=1` sweep now takes the
  bounce path and passes by construction.
- Not reachable from userspace: `AF_ALG` only exposes algorithms that are
  synchronous and do not allocate memory, so testing needs an in-kernel module.
- Throughput was not measured, and the bounce copy costs performance for
  multi-segment requests.
- No UART adapter was present on the host; evidence is SSH-only.
- These results apply only to the exact artifacts above.

**Correction (2026-12-13, [XTS record](2026-12-13-crypto-xts.md)):** `CONFIG_CRYPTO_SELFTESTS` was not enabled on this trial, so `selftest : passed` here means no self-test ran; it is not evidence. Only the cross-check below is. The real self-tests for these algorithms first ran and passed on `7.2.9-a733-trial-20261213T164548-00057-g6d9afe507501`.
