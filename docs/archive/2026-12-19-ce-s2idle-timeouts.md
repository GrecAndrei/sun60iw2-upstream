# A733 crypto engine timeouts during s2idle (2026-12-19)

## Symptom

During every s2idle sleep the crypto engine logged, roughly every 11.26 s:

```
sun60i-ce 4603000.crypto: timeout: ISR=0x1 TSR=0x0 ERR=0x0
```

The engine had finished the task (`ISR` flow 0 set), but the completion
interrupt never reached the driver. Each failure also reset the engine.

The same lines appear in older captures that were not inspected at the time:
`a733-uart-s2idle-ce-20261219T145111Z.log` and `a733-uart-usb3A-20261219T142444Z.log`.

## Cause

The hwrng core's fill thread (`hwrng_fillfn`) is not freezable, so it keeps
reading the engine's TRNG after device interrupts are suspended for s2idle. Each
read waits 1 s for the completion, times out, and the thread sleeps 10 s before
retrying, which gives the observed 11.26 s period. The driver had no
system-sleep PM callbacks.

## Fix

Kernel commit `f421f38ef` on `debug/a733-v7.2.9` ("crypto: sun60i-ce: refuse
tasks during system sleep"). The suspend and resume callbacks set and clear a
`suspended` flag under the engine mutex. Taking the mutex also waits for a
running task. While the flag is set, `sun60i_ce_run()` returns `-EBUSY`
without touching the hardware. The hwrng thread treats that as a failed read
and sleeps quietly.

## Hardware evidence

All checks were done over SSH. The UART was disconnected, so there is no UART
log for this test.

- Kernel `7.2.9-a733-autoload-20261219T171639-00082-ge86b0b86ece4`, Image
  `f0d91dadddd6ab50b60097bdded61a9848b54df537984fcd4f22d52d719f8ca6`, DTB
  `c1a1179882f3a427929f85d368d731a60e1575e6d04156bdbd64d6a07bf52cb8`.
- **Stock module** `363122e40eb706cd521b6d3533c3be0c68bf03c0fd4c5be956a6269deeb7009e`.
  The board was put to sleep with `rtcwake -m freeze` and a minute-aligned
  wake. It slept from 962.2 s to 1060.6 s and logged 5 timeouts, at 1003.7 s
  and then every 11.26 s.
- **Fixed module** `333e2edc56ea3ee7c17dbbbf361553d6182a2f834162052caea846a66364d893`,
  built from the same source plus the fix. It slept from 1084.6 s to 1180.6 s
  and logged 0 timeouts. Afterwards, `/dev/hwrng` returned 256 bytes, all 18
  registered `sun60i-ce` algorithms reported `selftest: passed`, and Wi-Fi was
  still up.
- UART capture of the bug on a debug build with the same driver:
  `a733-uart-clkseq-full-20261219T174956Z.log`
  (`b22bccbed1cae6a8c08678fe766abe65728fedca055999bfb2b61e55e2705691`), in
  rounds 1 to 4.

The stock module is backed up at `/root/ce-sleep-backup/` on the board. The
installed module was replaced by hand. The next full OTA deploy installs the
module from the build tree.
