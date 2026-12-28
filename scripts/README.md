# Script catalog

Run scripts from the repository root unless a guide says otherwise. Defaults
are workspace-relative where possible. Inspect device and mount arguments
before every command that uses `sudo`.

## Safety levels

- **Check** — reads source or creates ignored validation output.
- **Tree write** — regenerates source or modifies a supplied kernel checkout.
- **Board write** — changes an SD card, boot files, raw sectors, or a running
  board. These commands require deliberate target verification.

## Validation and documentation (Check)

- `check-repository-layout.py` — validate links, path hygiene, script catalog,
  patch boundaries, and tracked-output rules.
- `validate-factory.py` — generated files are current, and clocks, resets and options fit the device trees.
- `check-a733-build.py` — read-only Image/DTB/module release, embedded config,
  required boot features, calibration wiring, module-index inputs, and hashes.
- `test-a733-readiness.py` — run all tests in `tests/`. They never access the
  real board or card.
- `refresh-documentation.py` — regenerate or check `docs/status.md`.
- `report-aic8800-progress.sh` — write ignored local AIC8800 validation summary.

## AIC8800 generation and compile checks

- `generate-aic8800-upstream.sh` — **Tree write**; regenerate owned driver and
  review snapshot.
- `export-aic8800-kernel-skeleton.sh` — **Tree write**; export into a supplied
  Linux tree.
- `check-aic8800-dtb.sh`, `check-aic8800-skeleton.sh`, and
  `check-aic8800-skeleton-full.sh` — **Tree write**; regenerate/export before
  compile checks, so use a checkout intended for integration testing.

## Kernel, bootloader, and media operations

- `apply-patches.sh` — guard/list command. It refuses application because no
  validated active Linux patch series exists.
- `update-sd-boot.sh` — **Board write**; guarded Image/DTB update of an explicit
  boot partition with backup and read-back verification. Pass `--root-uuid` for
  a card other than the development card.
- `a733-card-check.sh` — card UUID and pending-trial checks, sourced by the
  scripts that write to a card.
- `build-a733-boot-package.py` — put mainline U-Boot and an open BL31 into a boot package.
- `build-a733-uboot.sh` — build the separate legacy recovery U-Boot package.
- `emulate-a733-boot0.py` — run the vendor boot0 in an emulator and record its register accesses.
- `emulate-a733-spl.py` — the same for our open SPL, optionally up to the start of BL31.
- `emulate-a733-fel.py` — rehearse a USB boot of the SPL with the real `sunxi-fel`, up to the U-Boot prompt.
- `emulate-a733-uboot.py` — run U-Boot proper with a copy of the SD card and the HDMI output, and save the picture.
- `a733-fel-usb-shim.c` — stand-in for libusb that connects `sunxi-fel` to that emulator (built by it).
- `compare-a733-dram-traces.py` — compare the RAM setup in two such recordings.
- `capture-a733-dram-tuning.py` — turn the results of a memory training into the timing table of our SPL.
- `check-a733-board.py` — run on the board over SSH: read the PMIC, the SPI flash and the slot power pin before a first run.
- `a733_emulation.py` — the board model that both emulators use (a module, not a command).
- `extract-a733-training-fw.py` — take the closed RAM training program out of your own
  boot0 image; the SPL build needs it as a file. Do not commit the result.
- `flash-a733-uboot.sh` — **Board write**; backup, raw write, and verify a U-Boot
  package on an explicitly selected device.
- `fix-vendor-root-mmcblk1.sh` — **Board write**; repair vendor root-device boot
  configuration on mounted media.
- `flash-vendor-for-dump.sh` and `restore-mainline-boot.sh` — **Board write**;
  temporary vendor-kernel comparison workflow and its restore operation.

## Remote board deployment and access

- `find-a733-host.sh` — locate the board and verify its pinned SSH host key.
- `a733-ssh.sh` — connect through the verified discovery helper.
- `deploy-a733-ota.sh` — **Board write**; build, upload, and optionally reboot
  into a guarded one-shot trial.
- `deploy-a733-ota-offline.sh` — **Board write**; stage a guarded one-shot
  trial on an explicitly supplied mounted SD root and whole-device path.
  `--check-only` is read-only preflight (temporary host files only), including
  rollback pairing and firmware checks; a read-only rootfs mount is allowed.
  Both OTA installers copy matching `modules.order`, `modules.builtin`, and
  `modules.builtin.modinfo` before depmod. Retained metadata is snapshotted
  from the installed rollback release; use `--rollback-metadata DIR` to supply
  its original build/install metadata if missing. Empty stubs are rejected.
- `a733-wifi-healthcheck.sh` — check association, routing, SDIO state, and fatal
  transport counters.
- `install-aic8800-modules.sh` — **Board write**; install Image, DTB, modules,
  firmware, and boot helpers onto a selected root filesystem.
- `install-a733-modules.py` — **Board write**; install every ordered module from
  a module-root package matching the running designated board. Checks root UUID,
  full vermagic, paths, existing-payload collisions and copied hashes before
  depmod. The narrow OTA installer does not automatically install these
  additional modules.

## Installed board assets and diagnostics

The deployment/install scripts consume these files; they are not general host
commands unless copied to the board:

- System on the NVMe drive: `a733-ssd-root.sh`, `a733-ssd-root-ok.service`.
- Boot/OTA: `a733-ota-commit.sh`, `a733-ota-commit.service`,
  `a733-ota-trial-boot.txt`.
- Wi-Fi startup for the 7.1.3 fallback only (current kernels autoload the
  in-tree driver): `a733-sdio-clock.sh`, `aic8800-wifi-bringup.sh`,
  `aic8800-wifi.service`, `wifi-up.sh`.
- Wi-Fi tests: `wifi-monitor.sh`, `wifi-station.sh`,
  `wifi-inject-probe.py`, `sdio-electrical-checklist.txt`.

- `../tools/a733-watchdog-expiry.py` — **Board write/reset**; explicit `--expire`
  performs a bounded watchdog timer test on the authorized root UUID only.
  Refuses pending trials, an active/systemd-owned watchdog, or nowayout; if no
  reset occurs, attempts disarm and fails rather than deliberately hanging.
  Confirm recovery with UART and a changed boot ID, not SSH loss alone.

- `snapshot-a733-build.py` — copy a validated build into a new host artifact
  bundle, revalidate the copied Image/DTB/modules/config/metadata, record hashes
  and full vermagic, and mark files read-only. Existing bundles are refused.
  Example: `python3 scripts/snapshot-a733-build.py KERNEL ARTIFACT_DIRECTORY`.
  These snapshots are not filesystem-immutable or hardware-tested by creation.

### Maintained WIP integration patches

- `export-a733-patch-series.py` — export the clean committed 7.4 integration
  delta as subsystem-split `git format-patch` files, recording base/tip/tree,
  ordered series, and SHA256 hashes. Unclassified paths or a dirty integration
  tree are refused. `--replace` preserves the previous export under artifacts.
- `check-a733-patch-series.py` — verify hashes, replay the complete series with
  `git am` from its clean exact base in a fresh artifact-local worktree, and
  require final-tree equality with the integration tip. `--build` additionally
  builds the full defconfig, Image, DTBs, modules, and AIC8800 checks. Replay
  trees/logs are retained under workspace `artifacts/patch-series/`.

Use `python3 scripts/export-a733-patch-series.py --replace` after committed
integration changes, then `python3 scripts/check-a733-patch-series.py --build`.
Run the full build through managed background-process tooling. The maintained
export lives under `patches/wip/linux-v7.4/`; it is not an active series or an
upstream submission. Intermediate commits and boot-only subsets are not
independently validated. AIC8800 drafts remain separate from platform patches.

### Host kernel release notifications

- `check-kernel-releases.py` — fetch kernel.org release metadata only; notify
  about newer patches, new stable branches, and explicit EOL or an unlisted
  branch. Default host integration baseline: 7.4 (not the board version).
  Atomic state under `$XDG_STATE_HOME/a733-kernel-monitor/` suppresses repeats;
  failed feed/desktop delivery does not consume alerts. `--feed-file` is offline.
- `test-kernel-release-monitor.py` — offline notifier regressions.
- `install-kernel-release-monitor.sh` — install for the current host user and
  enable the daily systemd timer; backs up existing installed files.
- `a733-kernel-release-monitor.service` and `a733-kernel-release-monitor.timer`
  — user-session notification service and daily timer with a randomized delay
  and catch-up after missed runs. No kernel downloads, builds, deployment,
  sudo, board commands, or automatic reboot.

Run `./scripts/install-kernel-release-monitor.sh` on the host. Requires Python,
user systemd, and `notify-send`. View alerts with
`journalctl --user -u a733-kernel-release-monitor.service`; disable with
`systemctl --user disable --now a733-kernel-release-monitor.timer`.
Change the installed service's `--baseline` argument when adopting a new kernel
baseline, then reload user systemd. No lingering is enabled: the timer runs
while the user manager is running and catches up on the next session.

Keep credentials, firmware blobs, captured logs, staged boot files, and rootfs
content outside this repository under workspace `artifacts/`.
