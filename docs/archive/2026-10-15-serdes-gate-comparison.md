# Guarded SerDes USB gate comparison — 2026-10-15

## Scope and recovery boundary

The owner explicitly lifted the offline-only restriction and authorized guarded
hardware trials. This comparison is identity-only: both variants stop before
PHY initialization, xHCI creation, PMA/lane work or voltage/rate changes. The
known-good USB2 boot set and preserved 7.1.3 fallback are not promoted over.
The raw OTA marker provides next-reset recovery, not a watchdog; a hang may
still require a physical reset.

The designated root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf` and Orange Pi
4 Pro identity were verified over pinned-key SSH and the persistent UART console.
The initial boot ID was `df46bd5a-809d-4bce-a97c-b2d425f43ba0`, running
`7.2.9-a733-host0-20261011T124926-00006-g17bba91987fe`. Active and rollback
Image/DTB hashes, all 13 installed modules and full vermagic, four USB2 HCD
bindings, active watchdog (16-second hardware timeout, 15-second systemd feed),
and the retained 7.1.3 payload hashes passed verification. Initial temperatures
were about 39–41 C; no stress or DVFS experiment was performed.

A fresh full boot/three-release module backup was captured at
`artifacts/backups/a733-before-serdes-u2-20261015T145355/`; its archive hash and
embedded known-good boot/rollback/fallback payloads and active module hashes
passed. The roughly 1.3-GB boot tree took about 13 minutes over Wi-Fi.
An initial inventory command used an invalid multi-target `findmnt` form;
a second preflight incorrectly treated the recovery kernel's built-in DWC3
sysfs directory as a loaded module. Both checks were corrected before staging;
that recovery kernel has DWC3 built in but its controller disabled in the DT.

## Exact matched cohort

Both newly sealed variants use unchanged experimental source
`3df3282f99aa86002902d0a1066fe3363012ff82`, including the offline hardening.
Release: `7.2.9-a733-serdes-hw-20261015-00017-g3df3282f99aa`.
Full vermagic: the release above followed by `SMP preempt mod_unload aarch64`.
Cross compiler: GCC 16.1.0; host compiler: GCC 16.2.1 20260810.

- Shared Image SHA256:
  `fca6fae265d92b5d86419f41f53a76473571a6a4d359dd1e458a1626e79d87db`.
- Prerequisites-only DTB SHA256:
  `225194ef653759468083b57f0c653dd5c3d9666fd0a72705c87b91fba99c1d3d`.
- Gate-enabled DTB SHA256:
  `48fd6920240a0d7996a014e4c7dc9a3ef46e340a900ecf564503f753e5b61e6c`.

Bundles: `artifacts/builds/a733-dwc3-serdes-hardened-20261015-{prerequisites,gates}/`.
Every tree payload except the DTB was compared byte-for-byte, including Image,
all modules and config. Flattened DT comparison found exactly one property
added in the gates variant: `allwinner,enable-usb-bus-gates`. Complete module
packages and per-bundle manifests were verified. The maintained host-C harness
passed again (55 baseline/56 hardened cases, including strict probe contracts).
This is a new cohort; it does not inherit the old sealed pair's hardware result.

## Hardware outcome

The guarded prerequisites-only control boot
`4aa3baee-7f1d-4b5c-85c0-28b1c6afa88b` passed exact-bundle/module and rail
preflight. Its single probe recorded `prior=00000000 observed=00000000`,
`reset-released=1 gates-trial=0`, and **GSNPSID `00000000` (unrecognized)**.
The wrapper was unbound afterward, all four USB2 HCD bindings remained intact,
and the helper found no cleanup-fault or kernel-fault messages. No promotion
or PHY initialization occurred. Next-reset rollback was requested after saving
the full final dmesg and SerDes clock-summary evidence.

UART subsequently recorded `prior trial did not commit; loading rollback
boot set` and the retained host0 kernel. The rollback check verified the
normal Image/DTB and 7.1.3 fallback hashes, a cleared raw marker and no pending
trial, then requested a normal reboot. The next normal boot passed the full
USB2/module/payload/watchdog baseline verification again before gate-enabled
staging. The SSH connection closing with status 255 during a requested reboot
is not treated as proof by itself; UART and subsequent recovery checks are
required.

The gate-enabled boot `4a4aa616-6b96-4249-bf57-e6f7046281b3` passed the same
preflight and verified all 19 installed modules. Its single probe recorded
`prior=00000000 observed=00030000 reset-released=1 gates-trial=1` and
**GSNPSID `33313130` (recognized)**. The explicit
`A733_SERDES_ID_VALID_STOP_BEFORE_PHY_INIT` marker was captured; probe error
`-125` is the intentional `-ECANCELED` stop, not an initialization failure.
The wrapper was unbound afterward, all four USB2 HCD bindings remained intact,
and no cleanup-fault/kernel-fault marker was observed. The final SerDes clock
summary showed zero logical prepare/enable counts, not a claim of restoring
all inherited physical clock state. Final temperatures were approximately
48–51 C. Next-reset rollback then booted the retained kernel and passed
payload/marker checks before a second normal reboot. Final normal recovery
passed the full original baseline verifier: known-good release and payloads,
all 13 installed module hashes/full vermagic, four USB2 bindings, active
watchdog, cleared marker, no pending trial and no OTA boot argument. The
7.1.3 Image/DTB hashes remained unchanged. UART captured
`A733_HARDENED_COMPARISON_COMPLETE_NORMAL_USB2_RESTORED_NO_PROMOTION`.
The board is left on normal known-good USB2, not either lab variant; UART
capture remains available.

### What this establishes

With identical Image/modules/config and the single explicit DT-property
difference, enabling the owned SerDes USB gate bits exposed the previously
zero DWC3 identity in this exact prerequisite sequence. The prior owned mask
was zero in both boots; the gates variant read back `0x00030000`.
This is concrete register-accessibility evidence, not universal necessity or
sufficiency, PHY/PMA/lane operation, SuperSpeed traffic, retention, or an
upstream-approved ownership/binding design. No extra CCU auxiliary OR masks
or early 100-MHz/PHY selector programming were needed for this narrow result.

## Evidence paths

- Baseline/backup: `artifacts/logs/a733-serdes-resume-baseline-fresh-backup-verified-20261015.log`.
- Persistent UART event/raw capture:
  `artifacts/logs/uart/a733-uart-serdes-20261015T145107Z.{log,raw}`.
- Build and sealing:
  `artifacts/logs/a733-serdes-hardened-{matched-build,seal-and-packages}-20261015.log`.
- Host-C regressions: `artifacts/logs/a733-serdes-hw-actual-c-regressions-20261015.log`.
- Control staging: `artifacts/logs/a733-serdes-hardened-control-stage-reboot-20261015.log`.
- Control preflight/ID/final capture:
  `artifacts/logs/a733-serdes-hardened-control-{postboot,id-capture,final-and-rollback}-20261015.log`.
- Gate-enabled capture and final/rollback request:
  `artifacts/logs/a733-serdes-hardened-gates-{id-capture,final-and-rollback}-20261015.log`.
- Machine-checked bundle/log/UART association:
  `artifacts/logs/a733-serdes-hardened-comparison-proof-20261015.{json,log}`.
- Final normal recovery:
  `artifacts/logs/a733-serdes-hardened-final-normal-recovery-20261015.log`.
- Frozen logs and UART prefix through the final recovery marker:
  `artifacts/evidence/a733-serdes-matched-20261015/SHA256SUMS`.

Final closeout verified the frozen evidence manifest and both original
historical comparison manifests unchanged. Repository layout, all 55 factory
checks, documentation refresh/check and whitespace checks passed in
`artifacts/logs/a733-serdes-valid-id-final-evidence-validation-20261015.log`.
No maintained kernel/DTS/provider implementation was changed by this trial.

DWC3 identity detection is established only for the exact gate-enabled cohort.
There is no physical-clock restoration proof, nor a SuperSpeed,
suspend/retention or upstream-readiness claim.
