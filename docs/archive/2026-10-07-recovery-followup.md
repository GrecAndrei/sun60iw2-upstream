# Recovery follow-up — 2026-10-07

## Verified on the development board

The simulated attempted-trial marker selected the retained
`7.1.3-00014-g39a71ec8b1de-dirty` kernel and matching Wi-Fi modules. The
rollback service restored boot artifacts and cleared the marker and pending
file. Re-arming the previously tested readiness build subsequently promoted
successfully at kernel timestamp `38.352429`; UART root autologin returned.

SSH verified root UUID `6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf`, the original
readiness Image/DTB hashes recorded in the preceding checkpoint, clear marker,
absent pending file, and zero failed services. Logs are workspace artifacts:

- `artifacts/logs/a733-rollback-runtime-20261007.log`
- `artifacts/logs/a733-return-from-rollback-runtime-20261007.log`
- `artifacts/logs/a733-wifi-soak-20261007.log`
- `artifacts/logs/a733-wifi-warning-audit-20261007.log`

The four-minute gateway connectivity check received 120/120 replies, zero
loss, and 1.974 ms average RTT. This is not extended stress or throughput
validation. Native MMC debugfs reports 46,153,845 Hz for SDIO; register
`0x82000002` was therefore not evidence of conservative 12 MHz timing.
The legacy helper now prefers a confirmed usable native clock and leaves
unknown register values untouched. Userspace `iw reg reload` returned success
without losing association or selecting a country. The initial builtin
cfg80211 request precedes rootfs availability; startup now retries the signed
database rather than weakening regulatory checks.

## Deployment metadata

Both OTA scripts stage matching module-index inputs before depmod and reject
missing/empty rollback metadata before changing boot/module payloads. Installed
rollback inputs are snapshotted; `--rollback-metadata DIR` supplies original
build/install inputs when necessary. Build-tree `modules.order` paths are
normalized to installed `kernel/` paths and `.ko` suffixes (Linux 7.1 build
inputs use `.o`). Installed metadata hashes are included in the trial manifest.
Online deployment checks the authorized root UUID before staging and again
before modifying boot payloads. The hermetic follow-up suite passes 59 tests,
including metadata rejection/copying and native/legacy SDIO clock handling.

The updated Wi-Fi helpers were hash-verified, backed up, installed atomically,
and exercised on the running readiness build. Native timing was left untouched;
association and the default route remained available. Evidence:
`artifacts/logs/a733-wifi-helper-validation-20261007.log`.

The watchdog candidate was subsequently deployed by the updated online OTA
installer and promoted at timestamp `38.636384`. Both candidate and retained
readiness module directories have nonempty matching index inputs, and dependency
dry-runs select core then SDIO from `extra/`. Exact promoted Image/DTB hashes,
clear guard, absent pending file, inactive watchdog, and zero failed services
were captured in `artifacts/logs/a733-watchdog-trial-runtime-20261007.log`.

The first early Wi-Fi hook preceded debugfs mounting and still skipped the
unknown register safely; the later hook verified native 46,153,845 Hz timing.
The helper now attempts the normal debugfs mount before its native-clock check.
The subsequent normal reboot confirmed native timing at timestamp `12.401202`
in the early hook as well as the later hook, without the clock-override warning.

## Watchdog evidence and pending validation

The shipped raw arm64 Image is primary evidence, not an ELF symbol file:

- Image SHA256: `fa1f28e4e6b53dc5976e626d3d104f5ac94255bd2df3e5e676ebba50eab81f9a`
- DTB SHA256: `d49dfb0b83234aa31f153348a7f6c92098642c780d5939a531f590a30cf97b77`
- `allwinner,wdt-v103` compatible at Image offset `0xf2b3f0`.
- Descriptor at Image offset `0xf2b540`, bytes `0c101404030100000000aa16`.
- RELA record at `0x1451c18`, type `R_AARCH64_RELATIVE`, links data slot
  `0xffffffc008f2b470` to descriptor `0xffffffc008f2b540`.
- Consistent 2 MiB-aligned Image VA base: `0xffffffc008000000`.

The descriptor layout cross-checks control/config/mode offsets `0x0c`, `0x10`,
`0x14`, timeout shift 4, reset mask/value 3/1, and write magic `0x16aa0000`
against secondary source interpretation and the existing mainline A523 driver.
No BSP code is imported. Full extraction evidence is
`artifacts/re/a733-vendor-watchdog-proof-20261007.json`.

The existing A733 DTS already has the A523 fallback and appropriate clock
inputs. The missing watchdog configuration is now enabled by the defconfig
generator, with nowayout disabled during development. A standalone binding
WIP adds the existing A733/A523 compatible pair. Image/DTB/module compilation
and embedded-config/full-vermagic/hash checks passed for
`7.1.3-a733-watchdog-20261007T184206-00017-g4510cd282aad-dirty`.
The snapshot is `artifacts/builds/a733-watchdog-20261007/`; Image SHA256 is
`cf8fba68035cfed8225157cc84a5de8a0234ab281c4fc409a3a2083cf63b7998`.
Factory validation passed 55/55 checks. Binding schema validation initially
could not run because dtschema was absent. An isolated artifact-local dtschema
2026.9 environment subsequently passed the watchdog binding/example check and
targeted validation of the actual candidate DTB, with no DTB diagnostics. The
binding build also reported an unrelated existing RTC schema parse warning and
missing optional yamllint; it was not a warning-free whole-tree schema audit.
Yamllint was subsequently installed and the binding check rerun successfully.

## Hardware watchdog expiry

The bounded expiry helper verified the board UUID, inactive `sunxi-wdt`,
nowayout=0, no pending trial, and no systemd runtime-watchdog owner. It opened
`/dev/watchdog0`, set 16 seconds, fed three times, then intentionally withheld
heartbeats with the fd open. It issued no reboot syscall or deliberate kernel
hang. UART captured a fresh boot; SSH subsequently verified the same candidate
kernel, clear marker, no pending file, recovered association/default route,
and zero failed services.

- Before: boot ID `effb81c5-94ba-46a0-8d7f-d8b0a5ef99fb`.
- After: boot ID `4148ebf4-ea84-4025-ac7f-9486516f68f6`.
- Logs: `artifacts/logs/a733-watchdog-expiry-20261007.log` and
  `artifacts/logs/a733-watchdog-expiry-recovery-20261007.log`.
- UART: `artifacts/logs/uart/a733-uart-20261007T175800.759566Z.log`.

The reusable helper refuses systemd ownership, active state, pending trials,
wrong UUID, and nowayout. If reset fails, it attempts disarm after a bounded
observation interval. Six additional hermetic regressions cover its refusal
and cleanup paths. The optional manager configuration requests a 15-second
runtime timeout (hardware rounds to 16) and a supported 16-second reboot
watchdog timeout. After installing the hash-verified configuration and a
manager reexec, the hardware state became active with timeout 16 seconds.
The 80-second feeding check retained the boot ID, received 40/40 gateway
responses with zero loss, and ended with association and zero failed services.
Evidence: `artifacts/logs/a733-systemd-watchdog-validation-20261007.log`.
A normal reboot returned with boot ID
`e10dba41-44fb-4a16-b773-91e96019e0d7`; systemd armed the watchdog at timestamp
`14.822618`. The post-reboot 40-second check retained that ID, active state,
16-second hardware timeout, 20/20 gateway responses, association, and zero
failed services. Evidence:
`artifacts/logs/a733-watchdog-persistence-runtime-20261007.log`.
The normal shutdown logged `watchdog did not stop!` during device handoff;
watchdog core emits this when an active fd is closed without magic release.
UART then showed systemd-shutdown reopening the watchdog with timeout 16,
followed by the normal restart. Do not suppress the diagnostic or interpret it
alone as an expiry failure.

## OTA promotion with runtime feeding enabled

A guarded `--self-test` reboot of the known-good watchdog boot set promoted
successfully at timestamp `38.296715`, while systemd had already armed the
watchdog at `14.800199`. SSH verified boot ID
`0bc71290-4f46-43fb-9889-c0b0ea576ba5`, exact candidate Image/DTB hashes,
active watchdog with hardware timeout 16, clear guard, absent pending file,
Wi-Fi association/default route, and zero failed services. UART autologin
returned. This proves normal promotion can coexist with watchdog feeding;
it is not a failed-trial watchdog/rollback test.

Evidence: `artifacts/logs/a733-watchdog-ota-selftest-20261007.log` and
`artifacts/logs/a733-watchdog-ota-selftest-runtime-20261007.log`.
The self-test now retains the watchdog boot set in `/boot/a733-ota/rollback`;
the previous readiness and older rollback artifacts remain in the coherent
host backup `artifacts/backups/a733-before-watchdog-scoped-20261007/`.

## Watchdog reset of an unpromoted OTA trial

Temporary lab-only instrumentation in workspace `artifacts/tmp/` suppressed
promotion with a trial-only unit condition. A separate trial-only oneshot
verified the root UUID, `a733.ota_trial=1`, attempted raw marker `a7 33 02 5a`,
nowayout=0, and both boot-set checksum files. It disabled manager feeding with
an override in volatile `/run`, opened the watchdog, set 16 seconds, synced,
and withheld heartbeats. It issued no reboot syscall or deliberate kernel
lockup; its bounded failure path attempts disarm and restores manager feeding.

UART evidence records:

- Trial boot ID `d7057e32-b702-4d49-bcc9-f3669b322860`.
- Expiry armed at `25.193627` (wall time `19:18:54.196Z`).
- U-Boot selected rollback at `19:19:18.923Z` after the reset.
- Rollback cleanup completed at `25.737178` in the fallback boot.
- Fallback boot ID `2f03ebe7-43eb-43bc-90d6-a618e51c12f8` and explicit
  `a733.ota_rollback=1` command-line flag.

This uses the same proven watchdog Image in both trial and retained slots:
it demonstrates reset/guard selection and cleanup, not a new cross-version
module-ABI test. Normal persistent systemd feeding returned on rollback because
the `/run` override disappeared. The first SSH cleanup attempt used a stale
mDNS address; UART showed DHCP address `192.168.50.151`, used with the existing
SSH configuration and a fresh root-UUID check.

Instrumentation script SHA256:
`37dd77c72fb580d73b6d9e744be9c9ff07410b44abaabb8d8a9ec82271caf0f9`.
Unit SHA256:
`7640ed4c824eaa30bbc87f9f0c162bc52a7fd2d117a2097ef7a4108f0b2bfa80`.
Staging and recovery logs:
`artifacts/logs/a733-watchdog-failed-trial-staging-20261007.log` and
`artifacts/logs/a733-watchdog-failed-trial-recovery-20261007.log`.
Recovery checks verified exact Image/DTB hashes, zero raw marker, absent
pending file and volatile override, active 16-second watchdog, and restored
15-second manager feeding. The temporary unit, enablement symlink, promotion
condition drop-in, and board-side instrumentation copies were removed; the
original promotion unit is effective again. The post-cleanup 40-second check
retained the fallback boot ID, received 20/20 gateway replies with zero loss
and 1.725 ms average RTT, and ended with association and zero failed services.

Hardware expiry and watchdog-triggered guard fallback are demonstrated. A
deliberately hard-locked kernel and firmware/kernel hangs before watchdog
arming remain untested. The guard does not arm the watchdog. The running
candidate has neither MAGIC_SYSRQ nor LKDTM enabled; no crash-injection module
or unsafe CPU-lockup instrumentation was deployed. PMIC power-off still
requires a person able to power the board back on.
