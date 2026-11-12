# A733 native USB2 reset-preclear isolation, 2026-11-12

## Result and scope

One guarded boot of the unchanged October 16 deferred-handoff bundle enumerated
USB storage through native DWC3/xHCI after a manual C sequence that precleared
only USB2 reset-release bit 4 while cycling UTMI bit 21. Bus gates 16/17 and PIPE
bit 20 remained unchanged in every write. Two direct, read-only 64 MiB transfers
matched the previously established digest. No automatic fix or promotion was
made. SuperSpeed, hotplug reliability and repeated-boot reproducibility remain
unvalidated. This does not establish whether the reset pulse alone suffices.

The earlier October 18 explicit C full-field-preclear trial had already
succeeded, despite the preparation-only endpoint in the existing archive note.
Its local evidence is `artifacts/logs/a733-preclear-first-manual-intervention-20261018.log`,
`a733-explicit-preclear-positive-read-test-20261018.log`, and
`a733-preclear-positive-guarded-recovery-20261018.log` in the same directory.
That trial used mask `00330010`; today's trial avoids attributing its success
specifically to any one of the fields cleared together. The older Python MMIO
path's implicit zero store is not a valid UTMI-only experiment.

## Exact artifacts

Paths below are workspace-relative. The reused sealed bundle is
`artifacts/builds/a733-dwc3-utmi-deferred-20261016/`; its SHA256SUMS passed.

| Artifact | SHA-256 |
| --- | --- |
| Image | `6b03e6c8e752e79de8ef39e7b4f9f1f96eeb5d378a17060e8fb3d6320af2a059` |
| Board DTB | `72f8fbf4e19d36a7fadb6d6f2f85484e9449e9e515ec27f355d81fed7eb75803` |
| build-set.json | `d411dbdece8a45fb2b836f5399132c33a03449e26b603d7b0a3c88f98d9e7205` |
| C diagnostic source | `1c33e89b6f41bb114e95073a60b6dc9412dc45b10f8252db6aebaf8d30225d09` |
| Reset-mask diagnostic binary | `573570f2173343b9a9aaa2614adb512ae62d9421909c0fe9950908e0be5ed631` |
| Cohort payload manifest | `cf54124b20034ad01d45f2a6fc3dee1f98c5d926476cc4c65736d039fb5bb54c` |

Release and full module vermagic:

```text
7.2.9-a733-utmi-deferred-20261016-00040-g81d908734ee5
7.2.9-a733-utmi-deferred-20261016-00040-g81d908734ee5 SMP preempt mod_unload aarch64
```

All 19 candidate module hashes and full vermagics were checked during guarded
preparation. The diagnostic used the existing experimental source
`artifacts/experiments/a733-serdes-direct-u2-trial/tools/testing/a733-usb-preclear-lab.c`,
compiled statically with `-std=c11 -O2 -Wall -Wextra -Werror
-DA733_PRECLEAR_MASK=0x10`. Its existing RAM-only test passed 125 actual-C
field-preservation/early-fault-restoration cases. Disassembly confirmed
`dmb sy; str w1,[x0]; dmb sy; ldr w0,[x0]; ret` for the word-store helper.
No kernel source was changed; the separate offline teardown fix was not tested.

## Guarded hardware sequence

Target root UUID was verified as `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`.
Trial boot ID was `494a0f8c-b96b-4a02-89c5-0fc286cf5638`. Pending state,
raw recovery marker, promotion suppression and the PID1-managed 16-second
watchdog were verified. The OTA guard provides next-reset rollback, not a
watchdog. The maintained deployment script staged the sealed bundle without
promoting it. Helpers were isolated in `/root/a733-usb-reset-isolation-20261112`.

The initial native probe completed xHCI reset with `ret=0`, capability
`01200030`. Automatic deferred handoff at uptime 79.059684 changed
`00330010 -> 00130010` but did not enumerate the attached stick. All four legacy
HCDs had been restored and the native root hub held active before intervention.
The initial USB2 PORTSC was `000002a0`; MFIndex advanced, which is not proof of
a working physical PHY clock or USB transfers.

The first and only manual MMIO intervention in this boot was:

```text
EXPLICIT_PRECLEAR mask=00000010 before=00130010
writes=00130000,00330010,00330000,00130010 ret=0
```

These four word stores at `0x06c00008` alternate reset-release bit 4 while
asserting then restoring UTMI bit 21, with the existing nominal 20 ms delay
before the third store. No gates or PIPE selector were precleared. The final
register equalled its initial value. The journal records `manual_mmio=true`,
`automatic_success=false`, `promoted=false`.

The stick `090c:1000` then appeared under
`/sys/devices/platform/soc/soc:usb3/6a00000.usb/xhci-hcd.0.auto/usb1/1-1`
at 480 Mbit/s. Its single whole block device and partitions were unmounted,
not swap, and set software read-only before testing. Two direct reads of
67,108,864 bytes took 4.301 and 4.324 seconds, respectively (14.881 and
14.801 MiB/s). Both hashes were:

```text
06065c51d75c3bbaed9ae8f96cd199f6e11f1af22d2f2bdb52c0a74460df7d64
```

No new kernel messages appeared during those reads. Enumeration did emit the
existing xHCI diagnostic `Can't reset device (slot ID 1) in default state`;
it nevertheless completed storage enumeration and the reads. The initial
probe also emitted the known deprecated-workqueue warning. Neither is hidden
by a claim of warning-free operation. A 10000M SuperSpeed root hub alone does
not validate a SuperSpeed link.

## Recovery and retained evidence

Controlled teardown quiesced legacy HCDs, removed the experimental wrapper,
observed zero functional clock votes and restored clock fields and all four
legacy HCDs before reboot. Guarded rollback boot ID was
`21de8989-8eaa-46fe-8c56-e99ee0cc5fc4`. Baseline payloads, 13 module hashes and
full vermagics, cleared marker/pending state and watchdog were verified before
a second reboot to normal operation.

Final normal boot ID was `2b197e8f-7c07-411e-8185-8a2074a1b14c`, release
`7.2.9-a733-host0-20261011T124926-00006-g17bba91987fe`, with no OTA argument,
all four baseline HCDs and no bound native DWC3. Both read-only recovery and
resume-preflight verifiers passed. Normal/rollback Image SHA-256 remained
`9cd83acac4640cb6304a7a3bc60710ab13d431d4b30c1a5273ad1cafba1ab0bc`;
DTB remained `1f2e41f0a3a96735c354669299d025d1ef3238534ce6e942b1b257e9e96aa481`.
The preserved 7.1.3 Image/DTB hashes also passed. Final temperatures were about
45–46 C, without stress testing or voltage/frequency experiments.

Local logs use prefix `artifacts/logs/a733-reset-isolation-` and suffix
`-20261112.log`: `stage`, `native-probe`, `first-cycle`, `read-test`,
`kernel-filtered`, `recovery`, `rollback-verified`, `normal-preflight`,
`normal-recovery-verified`, and `uart-snapshot`. The completed state journal is
`artifacts/logs/a733-reset-isolation-state-20261112.json`.
`artifacts/logs/a733-reset-isolation-evidence-20261112.sha256` pins the journal,
comparison/transfer/recovery logs, UART snapshot and cohort helper hashes.
The frozen UART snapshot hash is
`c016c604b44afaa4acb0724cb57299f072b810bada0e12019c34454ce80c6ba0`.

Persistent interactive UART service `a733-uart` remains running. Its active
capture is `artifacts/logs/uart/a733-uart-20261112T185837.821631Z.{log,raw}`.
The receive failure at session start was USB adapter EPROTO, resolved by a
USBDEVFS_RESET of the verified `1a86:55d3`, serial `5958005183` adapter only.
OMP console input/output uses `write/read proc://a733-uart`, not competing
readers or repeated parsing of a raw capture.

## Follow-up: reset-only sequence, no additional UTMI cycle

A second fresh guarded boot of the same sealed bundle tested the four-store
sequence with UTMI forcing disabled. Trial boot ID:
`aa3a07cb-17ff-4c22-91d8-621ec837ee87`. The same target identity, recovery guard,
promotion suppression, module hashes/vermagics, legacy-host restoration and
native-root PM conditions were checked. Automatic handoff again completed,
this time at uptime 50.072312, without enumerating the native stick. Initial
USB2 PORTSC was again `000002a0`. This boot's first and only manual cycle was:

```text
EXPLICIT_PRECLEAR mask=00000010 before=00130010
writes=00130000,00130010,00130000,00130010 ret=0
```

Only reset-release bit 4 changed. UTMI bit 21 remained clear and bus gates
16/17 and PIPE bit 20 remained set throughout. The four-store order and nominal
20 ms delay between the second and third stores were retained from the prior
trial. This means two short reset assertions separated by about 20 ms with
reset released, not one reset held asserted for 20 ms. The exact single-pulse
requirement and minimum timing remain untested.

The stick `090c:1000` enumerated on the same native xHCI path at 480 Mbit/s.
Two unmounted, software-read-only, direct 64 MiB reads took 4.179 and 4.155
seconds (15.316 and 15.405 MiB/s); both matched the digest recorded above.
No new kernel messages appeared during these reads. Enumeration retained the
same xHCI slot-default-state diagnostic noted in the previous trial.

**Conclusion:** an additional manual UTMI cycle was unnecessary for this
successful intervention. The bundle's earlier automatic UTMI handoff was still
present; this is not evidence that all UTMI handling can be removed. A late
reset-only sequence is sufficient in this observed boot, not yet a proven
automatic startup fix or a repeated-boot reliability result. No kernel source
was changed and nothing was promoted.

### Diagnostic variation and evidence pins

The lab C diagnostic gained compile-time `A733_UTMI_FORCE_MASK`, defaulting to
the previous UTMI bit and accepting only that bit or zero. This cohort compiled
with both `-DA733_PRECLEAR_MASK=0x10` and `-DA733_UTMI_FORCE_MASK=0`; the other
flags and target/MMIO guards were unchanged. The actual-C RAM-only regression
harness passed 125 preservation/restoration cases for each forcing mode,
250 total, under AddressSanitizer/UndefinedBehaviorSanitizer. AArch64
disassembly again showed the word store and barriers recorded above.

| Artifact | SHA-256 |
| --- | --- |
| Diagnostic source | `cf62a60987b0dab4206c56be3a4bd87e3b9aa1fbc624a3dd79af15662ae864da` |
| Regression harness | `fa836e51974c4c33e776d3269f94e2a897c4fbfa99138e22a3030d0ccfe910c3` |
| Reset-only binary | `0d67b82a1e1ac371a35875fdd13a663e8a54d9ce55be8fb3d954c972ee7755a6` |
| Payload manifest | `7ace3592c791b13b50c41905afabff611789d83e0f1b326bae5e57005649ad67` |
| Observe/cycle coordinator | `4502668ac31611b771b365f908cd2e509165b3fab1f8d881927e42cff86a830a` |
| UART snapshot | `eb9ffb97de4b8515436fff1f15636ca5f4dc9a271ecd1808f2b6fb519921d738` |
| Evidence hash manifest | `9c22f9dc9eff84f0b0d27fa029e2e2a3253f8f32c97ea4dbce4ad93913811f4d` |

Local helpers and frozen source/harness copies are in
`artifacts/tmp/a733-reset-no-utmi-helpers-20261112/`; the diagnostic executable
is `artifacts/tmp/a733-usb-reset-no-utmi-20261112`. The separate remote helper
namespace is `/root/a733-usb-reset-no-utmi-20261112`. Payload and coordinator
hashes matched before use. Logs have prefix
`artifacts/logs/a733-reset-no-utmi-` and suffix `-20261112.log`: `preflight`,
`stage`, `native-probe`, `first-cycle`, `read-test`, `kernel-filtered`,
`recovery`, `rollback-verified`, `normal-preflight`,
`normal-recovery-verified`, and `uart-snapshot`. The completed state journal
has the same prefix and suffix `state-20261112.json`; the hash manifest is
`artifacts/logs/a733-reset-no-utmi-evidence-20261112.sha256`.

Controlled teardown completed with restored clock fields, zero functional
votes and all four legacy HCDs restored. Guarded rollback boot
`732f3a76-e530-4570-b30b-6e487b7a6021` passed the baseline recovery verifier.
Final normal boot `0d37d532-d888-4588-9240-225780c3d862` passed both resume
preflight and recovery verification: host0 release and payload hashes unchanged,
13 matching module hashes/full vermagics, no OTA argument or pending state,
cleared raw guard, all four legacy HCDs, no bound native DWC3, watchdog active,
and preserved 7.1.3 hashes intact. Final temperatures were about 46–49.5 C.
Persistent interactive UART remains available.

The next integration question is where to perform the reset sequence under
kernel ownership after the existing handoff, without racing xHCI enumeration
or disturbing connected devices. This manual experiment does not establish
that inserting it at an arbitrary probe point is safe.
