# 2026-10-07 A733 development checkpoint

Dated evidence for Orange Pi 4 Pro, not a general release validation claim.
The tested binary was built from integration base `05d39b65c4ef` plus the local
changes preserved in the build bundle's `integration-local.patch`. Subsequent
checkpoint commits preserve those changes; their HEAD is not the release string
of the already tested binary. Do not rebuild modules alone with a new Git suffix
and install them beside this Image.

## Exact tested build

Release:
`7.1.3-a733-readiness-20261007T164002-00015-g05d39b65c4ef-dirty`.

SHA256:

- Image: `d0dc4e584c11dde9f5631223c0ecdeb0b00e0e9dc5fc3bf9fd2d7c789bb48b9d`
- Orange Pi 4 Pro DTB: `ff3d828b91878d4a4bf7dbc33404d56c82e29d65046ad0ddf68efa18a2d8a114`
- AIC8800 core: `2261075be4e92c3a6db32d28ec790ba950ba3b18d724b571a848729ead77b547`
- AIC8800 SDIO: `e35d56f9e9ebac0fb640c9b39bdf92e9e36969be55e87eeac0b58d32bcb30587`

Local bundle: `artifacts/builds/a733-readiness-20261007T164002/` (workspace-relative).
It contains configs, source snapshot, integration diff, hashes, and build logs.
The retained card Image/DTB were kept for rollback, with modules rebuilt from
`39a71ec8b1de` and the retained Image's exact embedded ABI configuration.
Only automatic Git suffix generation was disabled to reproduce that release.
A dirty release string does not prove all historical source modifications are
recoverable; physical rollback compatibility still needs a test.

## Confirmed on hardware

- Guarded trial entered the exact kernel above and reached Arch Linux ARM.
- Matching Wi-Fi modules loaded, firmware started, association completed, DHCP
  supplied an IPv4 address, and a default route appeared.
- At kernel timestamp 53.452059, `a733-ota-commit` reported successful promotion.
  SSH subsequently confirmed the normal Image/DTB hashes, absent pending file,
  and clear raw OTA marker. The reserved bootloader area outside that marker
  was unchanged during staging.
- Both cpufreq policies registered. Firmware initially supplied 936 MHz, which
  cpufreq adjusted to the listed 1008 MHz OPP even with the userspace governor.
  Policies cover CPUs 0–5 and 6–7 and remained at 1008 MHz; regulator reporting
  showed 800 mV for each CPU supply.
- All five thermal zones returned plausible idle readings, approximately
  43–47 degrees C across the observations. This does not establish absolute
  calibration accuracy or high-load thermal protection.
- A software reboot returned to the promoted kernel, Wi-Fi and key-authenticated
  SSH recovered, and `/proc/cmdline` no longer contained the trial flag.
  Boot ID changed from `4a6abfe2-5f37-407f-9cde-3114dcf9cc31` to
  `9081fc1f-26f7-4a64-baf4-dcaa21de05d8`.
- Runtime checks found no failed systemd services and no matched kernel
  panic/Oops/BUG/call-trace messages.
- UART capture and command input work through a managed background process.
  Development-only root autologin on ttyS0 was installed and tested after a
  getty restart: UART commands returned `uid=0(root)` and `/dev/ttyS0`.
  The persistent drop-in is recorded in `configs/`; its across-reboot behavior
  has not yet been tested. SSH authentication and root password were not changed.
- Factory validation passed 55/55; hermetic readiness tests passed 41/41;
  full kernel/Image/DTB/module and AIC8800 skeleton builds passed before staging.

## Limitations and observed warnings

Physical next-reset rollback, PMIC power-off, sustained Wi-Fi reliability,
thermal accuracy/cooling, and DVFS beyond the initial transition remain untested.
There is no exposed `/dev/watchdog*` and no remote power/reset controller verified
in this session. A hard hang still needs human reset; power-off requires human
power-on. Do not enable stress or automatic frequency scaling yet.

The guarded SMHC1 workaround refused register value `0x82000002`; the conservative
clock was retained and Wi-Fi worked. An early pre-rootfs regulatory.db request
failed; association still completed, but regulatory behavior needs separate
review. The pair-only installer initially lacked module-index input metadata;
matching metadata was installed from both builds, warning-free depmod completed,
and dry-run SDIO dependency resolution selected core followed by SDIO. Those
metadata files are not automatically copied by the current deployment scripts.

UART root autologin grants root to anyone with physical console access; this is
an owner-authorized lab configuration, not a secure production default.

## Checkpoint source commits

Source repository (`feature/a733-boot-recovery`):

- `962a841`: generator, clock-parent, boot-config, and calibration fixes.
- `9406dae`: OTA recovery, build validation, tests, UART tools, and the
  development serial autologin sample.

Integration kernel (`debug/a733-v7.1.3`):

- `c59d1537a`: synchronized clocks, configs, DTS, and calibration handling.
- `4510cd282`: AXP8191 sleepable power-off preparation, still physically untested.

The booted artifacts retain the earlier dirty release string recorded above;
committing identical source does not rename those artifacts or constitute a new
hardware test of a rebuild at these revisions.

## Evidence locations (workspace-relative)

- `artifacts/logs/uart/a733-uart-20261007T175800.759566Z.log` and `.raw`:
  continuous capture covering trial, reboot, and UART shell verification.
- `artifacts/logs/a733-sd-stage-20261007T173059Z.log`: staging hashes, marker,
  bootloader-area comparison, metadata fix, and filesystem checks.
- `artifacts/logs/a733-first-trial-runtime-20261007.log`: SSH runtime checks.
- `artifacts/logs/a733-normal-reboot-runtime-20261007.log`: normal reboot checks.
- `artifacts/logs/a733-uart-autologin-20261007.log`: getty configuration changes.
- `artifacts/backups/a733-sd-before-trial-20261007T173059Z/`: pre-write backup.

These logs/binaries are local outputs, not files committed into the source tree.
