# Direct-socket USB2 functional trial — 2026-10-15

Following the [matched SerDes gate result](2026-10-15-serdes-gate-comparison.md),
the owner requested continued work toward functioning USB hosts. The next
isolated candidate permits normal DWC3 initialization after the recognized
identity, retaining the tested SerDes gates and existing experimental USB2 PHY.
SuperSpeed remains disabled; no PMA/lane or speculative CCU modifier writes
are added.

## Exact candidate

Experimental source `a54ff10d03de` on `3df3282f99aa`: only the identity-only
abort is removed, and its lab predicate renamed for the retained cached-ID
log. The hardened SerDes provider is byte-identical. The patch export
`artifacts/tmp/a733-direct-u2-full-init-20261015.patch` passed reverse checking.
This is not a change to the maintained integration kernel or WIP series.

- Release: `7.2.9-a733-direct-u2-20261015-00018-ga54ff10d03de`.
- Full vermagic: release plus `SMP preempt mod_unload aarch64`.
- Image SHA256:
  `3c1768716ecd1dd8eb97b0445e0716f2077c19a63636cdac33b80af237309118`.
- DTB SHA256:
  `48fd6920240a0d7996a014e4c7dc9a3ef46e340a900ecf564503f753e5b61e6c`.
  This is exactly the gate-enabled identity trial DTB, capped at high-speed.
- Bundle: `artifacts/builds/a733-dwc3-direct-u2-20261015/`.

Full Image/modules/DTBs, AIC8800 checks, copied snapshot revalidation, all
module vermagics and package hashes passed. The complete fresh backup and
normal USB2/fallback/guard checks passed again before deployment. Promotion
remains suppressed; the retained normal boot set was not replaced.

## Controlled probe boundary

The guarded helper verifies exact payloads, active watchdog, attempted raw
marker, root UUID and high-speed DT limit. It refuses mounted/swap USB media,
sets attached USB disk/partition software read-only, quiesces all four legacy
HCDs before the existing PHY's shared calibration writes, and bounds module
loads/sysfs probing. It restores host1 then host0 explicitly. On probe failure
it removes the wrapper before restoring HCDs; uncertain cleanup requests
next-reset recovery rather than claiming physical restoration.

## Outcome

Boot `7df92e1d-e537-49d5-b347-d808fd597ec5` passed exact-bundle/module
preflight. All four legacy HCDs were quiesced. The core read recognized
`33313130` but then timed out in `dwc3_core_soft_reset` (`-110`); no DWC3/xHCI
binding or direct-socket enumeration was claimed. Wrapper removal completed,
and explicit host1/host0 rebind restored all four roots and the attached USB2
hub. Final temperatures were about 50–51 C. Clean exit and rollback were
requested, followed by verified rollback and normal reboot.

## Bounded USB2-release follow-up

The shipped `combo_usb2_clk_set` at `0xffffffc008ab4930` conditionally sets
resource-0 offset-8 bit 4 during USB PHY init, after the earlier bus gate
setup. Exact Image SHA256 and the load/offset/OR/AND/select/store instruction
words are pinned by `artifacts/tmp/a733-usb2-release-host-tests-20261015.py`.
Secondary source labels this a USB2 PHY reset release; its necessity for the
soft-reset timeout remains a hypothesis until a new trial.

Isolated checkpoint `a71b89451` adds an explicit lab-only
`allwinner,release-usb2-reset` property. It first enables and checks bus gates,
then sets bit 4, saves/restores that additional owned field and retains
cleanup-failure poisoning. The property is rejected without gate enabling;
no frequency, voltage, selector, PMA/lane or auxiliary CCU changes are added.
Actual provider-C execution passed the existing 56 hardened cases plus 16
inherited-bit4 lifetimes and a failed-restoration/retry-poisoning case, under
ASan/UBSan. W=1, strict checkpatch and binding-document checks passed. These
are software tests, not physical sequencing proof. An initial test-wrapper
macro spelling failure was corrected and retained separately.

The next cohort is being rebuilt; no release-bit4 hardware outcome is yet
established. The maintained kernel and source PHY implementation are unchanged.

## Evidence

- Build/seal: `artifacts/logs/a733-direct-u2-build-seal-20261015.log`.
- Staging/reboot: `artifacts/logs/a733-direct-u2-stage-reboot-20261015.log`.
- Controlled probe: `artifacts/logs/a733-direct-u2-functional-probe-20261015.log`.
- UART: `artifacts/logs/uart/a733-uart-serdes-20261015T145107Z.{log,raw}`.
