# Direct USB2: successful reset, PHY clock handoff and bulk reads — 2026-10-16

This supersedes the direct-port blocker in the
[preceding investigation](2026-10-15-direct-usb2-functional-trial.md).
Results below are specific to the isolated artifacts and sequences named here.
No trial has been promoted; maintained integration support is unchanged.

## First functional result: live UTMI handoff

The paired-clock bundle `artifacts/builds/a733-dwc3-both-clocks-20261016/`
used experimental source `fc24338c61f5`, release
`7.2.9-a733-both-clocks-20261016-00036-gfc24338c61f5`, with full vermagic equal
to that release plus `SMP preempt mod_unload aarch64`.

- Image SHA256:
  `e8e5e550d58d7144876ca98d0c68565a5c7035e8fed0b95c36887d882abe76ca`.
- DTB SHA256:
  `7527c73557feb38d6bb1dfd05db0cb6f25d20f0323038c5a3c7935d8ecf49140`.
- Boot ID: `1f94507c-4f2a-43d1-bec9-1dc6ed7a25f0`.

The preceding PIPE-only candidate still failed native xHCI CMD_RESET.
With both alternate PIPE and UTMI clocks held and subsystem offset-8 bits
20/21 selected, native CMD_RESET completed and both xHCI root buses appeared.
The normal legacy HCDs and their hub were then restored. This alone did not
establish functional USB: an inserted stick produced no xHCI attach event.

The controller remained active, its USB2 port reported power but no device,
and the USB2 PHY interface status at `0x06b00000` read `02000000`. Existing
PHY control was `0x06b00010=000e2430`; no PHY tuning or voltage was changed.
A single guarded idle-controller RMW cleared only subsystem selector bit 21:
`0x06c00008: 00330010 -> 00130010`. PIPE selection, bus gates, reset release
and all CCF prerequisite votes were retained. xHCI capabilities remained
`01200030`; command/status immediately read `00000005`/`00000010`.
This is register/behavior evidence, not a measurement of clock waveforms.

Immediately afterward the stick enumerated as `usb 1-1`, high-speed, using
`xhci-hcd`, rather than through the legacy EHCI hub. Sysfs confirmed its path
under `soc:usb3/6a00000.usb/xhci-hcd.0.auto/usb1/1-1`, ID `090c:1000`, and
480-Mbit/s speed. The 1.89-GiB disk and both partitions appeared. Its initial
attachment logged an xHCI default-state reset diagnostic, but enumeration
and the subsequent reads completed; this is not a claim of warning-free
initial enumeration.

The disk and partitions were unmounted, not swap, and set software read-only.
Two independent `dd iflag=direct` reads of the first 64 MiB completed in
4.311/4.320 seconds, about 14.8 MiB/s. Both SHA256 digests were:
`06065c51d75c3bbaed9ae8f96cd199f6e11f1af22d2f2bdb52c0a74460df7d64`.
The kernel log had no additional messages during the read test. These are
actual bulk reads bypassing the page cache, not just root-hub registration
or device descriptors. No writes to the stick were performed.

Evidence:

- `artifacts/logs/a733-both-clocks-functional-probe-20261016.log`.
- `artifacts/logs/a733-direct-stick-in-live-state-20261016.log`.
- `artifacts/logs/a733-utmi-handoff-live-20261016.log`.
- `artifacts/logs/a733-direct-usb2-bulk-read-test-20261016.log`.
- `artifacts/logs/a733-both-clocks-post-handoff-functional-evidence-20261016.log`.
- `artifacts/logs/a733-direct-post-handoff-live-state-20261016.log`.
- UART: `artifacts/logs/uart/a733-uart-20261016T195021.047184Z.{log,raw}`;
  markers `A733_UTMI_HANDOFF_NATIVE_PHY_CLOCK_RUNNING` and
  `A733_DIRECT_USB2_480M_TWO_DIRECT_64M_READS_MATCH_NO_PROMOTION`.

## Isolated automatic-handoff candidate

Experimental commit `6de2edf08e364363cda87d47f4c45db0de6f6912` adds a distinct
lab DT and an opt-in, controller-phandle-scoped platform-bus notifier in the
existing lab provider. Only successful binding of the selected DWC3
controller's xHCI child triggers the bit-21 handoff. CCF prepare/unprepare
and the notifier share a mutex. Before prepare, after unprepare, for other
controllers/drivers and for repeated notifications it performs no transition.
Saved-field restoration and failed-cleanup retry poisoning remain in effect.
This candidate attempts the handoff in the driver rather than by a live
`/dev/mem` write; its initial automatic enumeration attempt failed below.

This notifier and phandle are experimental sequencing instrumentation, not a
stable DT binding or an upstream-ready host-driver design. All earlier lab
prerequisites and configured-host reset instrumentation remain in this cohort.
A minimal production sequence has not been established.

The candidate is `artifacts/builds/a733-dwc3-utmi-handoff-20261016/`:

- Release: `7.2.9-a733-utmi-handoff-20261016-00037-g6de2edf08e36`.
- Full vermagic: release plus `SMP preempt mod_unload aarch64`.
- Image SHA256:
  `2431eb76dffd4d4b3106572bdce592276dd7aebf93addbb82d4b8d2708bad939`.
- DTB SHA256:
  `512c9f4c49c3f190b910f1dec2ff4567c0a661cb2d9e3535c4e22c605bd1a296`.

Actual provider-C execution passed the 56 inherited ownership/probe cases
plus 64 selector/handoff/restoration lifetimes and filtering, idempotence,
readback-failure and poisoned-retry checks under ASan/UBSan. Binding-document
validation, strict source checkpatch, Image/modules/DTBs, sealed payload hashes
and all 19 module vermagics passed. An earlier staging-directory collision
interrupted packaging after the successful final build; the earlier directory
was preserved and the final bundle packaged successfully. Pre-style artifacts
were retained separately and not deployed.

The single-commit patch export
`artifacts/experiments/a733-utmi-handoff-20261016.patch` applies to exact
predecessor `fc24338c61f5e1c9e15a4c6fbb717e7ec796c44a`; index-only replay
produced the complete tip tree `1fa6d903e5312bee7b3532ecf272d4ba4443b7a6`.
This is not a complete upstream patch series. Replay/build provenance is in
`artifacts/logs/a733-utmi-handoff-patch-replay-20261016.json`.

Before staging, clean wrapper removal restored owned fields and released all
five functional-clock votes. Rollback and normal boot verified the retained
host0 Image/DTB, matching modules/full vermagic, preserved 7.1.3 payloads and
cleared pending/raw guard. Fresh normal boot was
`9d693d35-6dac-4a15-bc2a-d7e6c9b18134`, root UUID
`6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`; the active watchdog remained 16 seconds
with systemd's 15-second setting. Guarded candidate staging then completed
with promotion suppressed and persistent UART retained.

Fresh candidate boot `797ce9f7-59a9-4e25-8339-f891bde46068` passed native
CMD_RESET and emitted the automatic handoff at 78.449808 seconds, before
legacy-host restoration finished. It did **not** enumerate the attached stick
in that state. A bounded idle-source cycle after all legacy HCDs were bound
again selected bit 21 for 20 ms and cleared it again. The stick then appeared
on xHCI at 172.800469 seconds and the repeated read-only 64-MiB test passed
again, with the same digest. See
`artifacts/logs/a733-post-legacy-utmi-rehandoff-20261016.log` and
`artifacts/logs/a733-post-legacy-rehandoff-read-test-20261016.log`.
This is a second functional live test, **not** a successful automatic boot
result. Matching final register words alone are insufficient. The ordering
comparison does not yet isolate legacy PHY setup from controller/root-port
settling as the reason the earlier handoff was ineffective.

## Ordered automatic-handoff follow-up

Experimental commit `15377ba0bf84bedce53d9bf2ee0382734882a720` adds an
opt-in list of the four legacy HCD nodes. The builtin lab provider observes
bind/unbind notifications during the guarded helper's quiesce/restore cycle.
It retains alternate UTMI until both native xHCI binding and all four legacy
HCD bindings have completed. It then clears only bit 21 automatically.
This is an experiment in phase ordering, not a proposed cross-controller
binding or a general notifier/hot-load design. The original early-handoff
DT remains a separate variant; its negative result is preserved above.

The actual-C suite additionally passed all 120 permutations of the four
legacy bindings and the xHCI binding, verifying no premature handoff,
unbind tracking, wrong-driver rejection, idempotence and balanced exit.
Binding-document and strict source checkpatch checks passed. Image/modules/
DTBs, sealed hashes, all module vermagics and exact predecessor-to-tip patch
replay passed for `artifacts/builds/a733-dwc3-utmi-ordered-20261016/`:

- Release: `7.2.9-a733-utmi-ordered-20261016-00038-g15377ba0bf84`.
- Full vermagic: release plus `SMP preempt mod_unload aarch64`.
- Image SHA256:
  `184861daf021e441f37364caa38feb97c3186b52b81cb00ee8b0edd8a8c0a0ff`.
- DTB SHA256:
  `72f8fbf4e19d36a7fadb6d6f2f85484e9449e9e515ec27f355d81fed7eb75803`.
- Export: `artifacts/experiments/a733-utmi-ordered-20261016.patch`.
- Exact base: `6de2edf08e364363cda87d47f4c45db0de6f6912`.
- Replay tree: `74f3dbdc425c7020c609f38115e2948c47e441e4`.
- Replay proof: `artifacts/logs/a733-utmi-ordered-patch-replay-20261016.json`.

Fresh guarded boot `a68ce68b-ac53-4c7e-be78-179f20cbd859` passed native
reset and all HCD binding checks. The immediate last-host notifier cleared
bit 21 at 76.164403 seconds, but the stick did not enumerate. Thus this
ordering alone is still insufficient; it is not a functional automatic fix.
During wrapper exit native reset returned `-110` with zero capabilities.
The helper subsequently restored fields/votes and legacy hosts and requested
rollback; no promotion occurred. Logs are
`artifacts/logs/a733-utmi-ordered-automatic-functional-probe-20261016.log` and
`artifacts/logs/a733-utmi-deferred-pretrial-recovery-20261016.log`.

Full-reference sealed-DTB validation also exposed a lab binding error: YAML
flow lists had split unquoted comma-containing property names into separate
strings. Document-only schema validation had not detected this. Correction
`545fbd5bf` quotes those dependency entries; validating the identical sealed
DTB against that corrected entry and the compiled full reference schemas
passed. The original diagnostic is retained in
`artifacts/logs/a733-utmi-ordered-sealed-dtb-20261016.stderr`; the corrected
run uses the `a733-utmi-ordered-sealed-dtb-fixed-20261016` stem. This binding
correction does not change the tested Image or DTB, and does not confer
hardware validation on a rebuilt source tip.

## Deferred post-bind candidate

Experimental checkpoint `81d908734ee57bbbe931dc3c8abc94e4dd60e850` moves the
ordered transition to delayed work, with an experimental nominal 100-ms
settling interval after all five required bindings. The worker rechecks
prepared state, host readiness and cleanup poisoning under the state mutex.
Unprepare and notifier teardown cancel pending work before releasing resources.
This is a bounded timing experiment, not a specified PHY timing or a proven
explanation of the preceding failures.

The actual-C tests retain 56 inherited cases and 64 field-restoration lifetimes.
The 120 binding-order cases now also verify no MMIO from the notifier, readiness
loss before worker execution, deferred handoff and cancellation on exit. These
mocks do not execute a real kernel workqueue or establish scheduling guarantees.
Strict source checkpatch, binding-document validation, full Image/modules/DTBs,
sealed hashes, full module vermagics and targeted sealed-DTB validation with
the corrected binding and full kernel reference schemas passed.

Bundle `artifacts/builds/a733-dwc3-utmi-deferred-20261016/` has:

- Release: `7.2.9-a733-utmi-deferred-20261016-00040-g81d908734ee5`.
- Full vermagic: release plus `SMP preempt mod_unload aarch64`.
- Image SHA256:
  `6b03e6c8e752e79de8ef39e7b4f9f1f96eeb5d378a17060e8fb3d6320af2a059`.
- DTB SHA256 (identical to the ordered variant):
  `72f8fbf4e19d36a7fadb6d6f2f85484e9449e9e515ec27f355d81fed7eb75803`.

The four-patch lab follow-up export under
`artifacts/experiments/a733-utmi-handoff-stack-20261016/` cleanly replays from
paired-clock base `fc24338c61f5e1c9e15a4c6fbb717e7ec796c44a` to the complete
tip tree `d74fc08e1201070817aa87503ef20d7a7d6129b5`. Its manifest pins each
patch hash. It is neither a complete upstream port nor an active patch series.

Fresh guarded boot `10f9ac24-1cf1-4627-9d00-df37eb3bdc08` passed native
CMD_RESET and the deferred worker cleared bit 21 at 73.915522 seconds, but
again did not enumerate the already-connected stick. The nominal 100-ms
interval is therefore not a demonstrated fix. Runtime PM inventory found
both native root hubs suspended; setting the USB2 root's `power/control`
to `on` resumed it, but still produced no enumeration. Up to this negative
checkpoint, no additional direct MMIO writes had been made. The owner then
confirmed a physical unplug/reinsert: it also produced no enumeration.
No automatic enumeration or transfer success is claimed for this artifact.

The worker also logged the new kernel's deprecation warning for `system_wq`;
it did execute. This diagnostic is distinct from the enumeration failure.
Logs are `artifacts/logs/a733-utmi-deferred-automatic-functional-probe-20261016.log`,
`artifacts/logs/a733-native-root-resume-probe-20261016.log` and
`artifacts/logs/a733-deferred-before-rehandoff-live-state-20261016.log`.
USB inspection tooling installed for these tests is board package
`usbutils 019-1`.

### Deferred-cohort live positive control

A standard hub-class root-port Clear/Set `PORT_POWER` request pair returned
success, but status remained `00010000` even after Clear: an actual power cycle
was **not** observed, nor did these requests cause enumeration. The subsequent
guarded, idle 20-ms selector cycle `00130010 -> 00330010 -> 00130010` did cause
the stick to enumerate on xHCI at 480 Mbit/s at 1530.138236 seconds. Both direct
64-MiB reads matched the preceding cohorts' digest at 14.807/14.778 MiB/s,
without new kernel errors. This is a **manual positive control**, not an
automatic fix. The native reset on subsequent wrapper exit also passed.

The read helper was inadvertently reused with an `AUTOMATIC_DEFERRED` success
label. That label is invalid for this cohort; an explicit `A733_EVIDENCE_CORRECTION`
was appended to the read log and UART, without rewriting the original evidence.
Use the typed, hash-sealed classification in
`artifacts/logs/a733-deferred-live-positive-control-evidence-20261016.json`,
which records `automatic_success: false` and manual MMIO use. Supporting logs
are `artifacts/logs/a733-deferred-positive-control-rehandoff-20261016.log`,
`artifacts/logs/a733-deferred-live-positive-control-read-test-20261016.log` and
`artifacts/logs/uart/a733-deferred-live-positive-control-filtered-20261016.log`.

### Root-awake comparison and night pause

Fresh boot `b0e4915e-91cb-4a2f-a490-a6a49724ee1c` used the identical sealed
deferred Image/DTB with a hash-checked controlled-probe helper that kept the
native USB2 root awake **before** legacy restoration and handoff. Its PM state
changed from `suspended` to `active`; native reset passed and handoff occurred
at 58.024508 seconds. The stick still did not enumerate. Keeping this root
awake alone is therefore not a demonstrated fix; no transfer test was run in
this cohort. See `artifacts/logs/a733-utmi-awake-controlled-functional-probe-20261016.log`
and `artifacts/logs/a733-utmi-awake-after-probe-topology-20261016.log`.

The next diagnostic was prepared to repeat the known 20-ms idle selector
cycle with explicit, barrier-ordered 32-bit stores, rather than assume Python
mapped writes have identical access semantics. Local source is
`artifacts/tmp/a733-utmi-word-cycle-20261016.c`, built statically with
`aarch64-linux-gnu-gcc 16.1.0`; executable SHA256 is
`2f6927cfb14c3b03131813c6ba8bd455efd75f44ea50215932fa701adbb8c381`.
The disassembly under
`artifacts/logs/a733-utmi-word-cycle-store-width-20261016.disasm` verifies the
`str w` store and barriers. **This executable was not copied to or run on the
board before the owner requested the night pause.** Access width is only a
hypothesis; differences in cycle count and timing also require control.

Experiments stopped for the night. During exit the root-awake cohort again
returned native reset `-110` with zero capabilities. The helper nevertheless
verified restored fields and zero functional clock votes, restored all legacy
HCDs and rebooted to rollback. Rollback boot
`c261e846-4708-409a-b3fd-c99984fd3580` verified the retained host0 and preserved
7.1.3 payload hashes and cleared guard, then rebooted normally.

Final normal boot `6e459d3a-85a1-4921-bbce-383b47a2d717` was verified as
`7.2.9-a733-host0-20261011T124926-00006-g17bba91987fe` on the designated root
UUID, with no OTA trial/rollback arguments, no pending trial, zero raw guard,
all 13 matching module hashes/full vermagics, all four legacy HCD bindings,
and no bound DWC3 controller. Watchdog state was active with a 16-second timeout
and PID1's 15-second watchdog setting; reported temperatures were about 50 C.
UART capture remains available with only fatal-kernel notification watches;
all experimental event monitors were stopped. No trial has been promoted.

Recovery evidence is in `artifacts/logs/a733-night-pause-trial-recovery-20261016.log`,
`artifacts/logs/a733-night-pause-verified-rollback-to-normal-20261016.log` and
`artifacts/logs/a733-night-pause-normal-host0-verification-20261016.log`.
Before resuming hardware work, recheck the actual board/root UUID and recovery
state and use a fresh guarded trial namespace. Never run a diagnostic against
the normal baseline by assuming an old trial is still active.

### Offline follow-up, 2026-10-17

The requested shutdown reached UART `reboot: Power down` at 138.729797 seconds;
the bounded capture and hashes are recorded in
`artifacts/logs/a733-night-pause-powerdown-evidence-20261016.json`.
No board commands, deployments or power-on were performed during the offline
follow-up.

Offline review found a lab teardown race, not an enumeration fix. Driver core
sends `BUS_NOTIFY_UNBIND_DRIVER` before PM callbacks and `device_remove`, but
the deferred provider only invalidated readiness on the later `UNBOUND`
notification. A pending worker could therefore still switch UTMI during HCD
removal. Isolated commit `76f2974e28704c5e7dc69f7d9635a2f6852340e1` on
`debug/a733-utmi-offline-unbind-20261016` invalidates readiness at both events,
under the existing mutex, without adding register writes or changing timing.

An identical actual-C ASan/UBSan harness fails against the sealed trial
driver and passes with this change: 640 new pre/post-remove cases,
plus the existing 56 ownership/probe cases, 64 lifetimes and 120 binding
orders. Provenance and logs are in
`artifacts/logs/a733-offline-unbind-audit-20261017.json`.
The arm64 driver object builds, strict C-file checkpatch passes, and local
patch checkpatch passes with `--no-signoff`; this remains an unsigned lab
patch, not an upstream submission. **No replacement Image/DTB/modules bundle
was built or hardware-tested.** The sealed deferred trial bundle's hashes
were rechecked unchanged; its hardware results do not transfer to this fix.

The separate five-patch offline export is
`artifacts/experiments/a733-utmi-handoff-offline-stack-20261017/`.
Replay from `fc24338c61f5e1c9e15a4c6fbb717e7ec796c44a` exactly matches tree
`50a051a1905a94f072d6420c53f1269ee09f3e63`. The original four-patch hardware
trial export remains intact. This safety fix does not establish the cause of
the automatic-enumeration failure; the explicit 32-bit selector diagnostic
is still unrun.

## Limits

Only the tested high-speed direct-port sequence and read traffic are established.
SuperSpeed, PMA/lane initialization, shared DP/PCIe coexistence, suspend/resume,
reset-resume, full-/low-speed devices, write traffic and long-duration behavior
are not validated. CCF's reported clock rates are not physical measurements.
The sequence is not proof that all retained prerequisites are necessary, nor
that bit 21 universally has these semantics on other controllers or boards.
The normal host0 and 7.1.3 recovery sets remain preserved. Never promote
this experimental candidate automatically.

## Subsequent correction: Python preclear (2026-10-18)

The later explicit 32-bit C comparison and exact-interpreter RAM/binary audit
show that the successful Python `struct.pack_into` intervention was **not a
selector-only operation**: the packing path clears its four-byte destination
before storing the requested word. Original transfer logs remain valid, but
must not establish bit-21-only semantics or an automatic fix. See
[the follow-up investigation](2026-10-18-usb-python-mmio-preclear.md) for exact
module/executable hashes, extra reset/gate/PIPE transitions and limitations.
Do not repeat Python buffer-packing writes to MMIO.
