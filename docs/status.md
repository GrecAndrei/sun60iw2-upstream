<!-- GENERATED: scripts/refresh-documentation.py; do not edit manually. -->
# Live project state

This is an evidence report generated from the workspace. It records source and artifact state, not hardware-success claims.

Refresh with `python3 scripts/refresh-documentation.py`; verify with `python3 scripts/refresh-documentation.py --check`.

Board evidence for the Linux 7.4 default is recorded in [the promotion record](archive/2026-12-22-linux-7.4-default.md) and [the open BL31 record](archive/2026-12-22-open-bl31-kvm.md). Hardware validation is artifact-specific; checkout rebuilds do not inherit earlier results.

## Workspace roles

| Path | Role | Observable state |
|---|---|---|
| `projects/sun60iw2-upstream/` | tracked source and generator repository | `cleanup/a733-v7.4`; source Git changes are intentionally omitted |
| `kernels/a733-v7.4/` | primary integration build (`a733-v7.4`; match exact payload to hardware evidence) | `feature/a733-v7.4` at `4f477a2808c4`; 0 working-tree change(s) |
| `kernels/mainline-v7/` | Linux v7.0 comparison / export tree | `base/mainline-v7.0-clean` at `028ef9c96e96`; 0 working-tree change(s) |
| `kernels/a733-debug/` | experimental worktree only | missing or not a Git checkout |
| `references/orangepi-vendor-linux-6.6/` | vendor reference tree | `orange-pi-6.6-sun60iw2` at `2ac08e8c7`; 0 working-tree change(s) |
| `projects/sun60iw2-upstream.wiki/` | canonical local wiki checkout | `master` at `9e67a04`; 0 working-tree change(s) |

The source checkout's revision and Git-change list are intentionally omitted: committing this generated file must not make it stale by changing the state it reports.

## Hardware evidence policy

The exact proven-working vendor image is primary evidence of shipped hardware behavior. Prefer its extracted DTB, binaries, firmware, bootloader, and runtime captures; vendor source is secondary and may not match the image or board. See [`guides/reverse-engineering.md`](guides/reverse-engineering.md).

## Repository organization

- Result: **PASS** — `Repository layout: PASS`

## Generated-source validation

- Result: **PASS** — 54/54 checks passed; 0 failed.

## Source/integration synchronization

Userspace installation files under `configs/` are not kernel inputs.

- Exact file matches: 25
- Integrated fragment checks: 2
- Different files: 27
- Missing integration files: 1
- Different source/integration files:
  - `arch/arm64/boot/dts/allwinner/sun60i-a733-cpu-opp.dtsi`
  - `arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro-common.dtsi`
  - `arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dts`
  - `configs/sun60iw2_defconfig -> arch/arm64/configs/sun60iw2_defconfig`
  - `drivers/bluetooth/hci_aic8800.c`
  - `drivers/clk/sunxi-ng/ccu-sun60i-a733-cpupll.c`
  - `drivers/cpufreq/sun50i-cpufreq-nvmem.c`
  - `drivers/crypto/allwinner/sun60i-ce/sun60i-ce.c`
  - `drivers/mailbox/sun60i-msgbox.c`
  - `drivers/mmc/host/sunxi-mmc.c`
  - `drivers/net/wireless/aicsemi/aic8800/Makefile`
  - `drivers/net/wireless/aicsemi/aic8800/cfg80211_core.c`
  - `drivers/net/wireless/aicsemi/aic8800/cfg80211_core.h`
  - `drivers/net/wireless/aicsemi/aic8800/core_main.c`
  - `drivers/net/wireless/aicsemi/aic8800/core_types.h`
  - `drivers/net/wireless/aicsemi/aic8800/fw_protocol.c`
  - `drivers/net/wireless/aicsemi/aic8800/fw_protocol.h`
  - `drivers/net/wireless/aicsemi/aic8800/netdev_core.c`
  - `drivers/net/wireless/aicsemi/aic8800/sdio_io.c`
  - `drivers/net/wireless/aicsemi/aic8800/sdio_io.h`
  - `drivers/net/wireless/aicsemi/aic8800/sdio_probe.c`
  - `drivers/phy/allwinner/phy-sun60i-a733-dwc3-usb2.c`
  - `drivers/phy/allwinner/phy-sun60i-a733-serdes.c`
  - `drivers/pinctrl/sunxi/pinctrl-sun60i-a733.c`
  - `drivers/pmdomain/sunxi/sun55i-pck600.c`
  - `drivers/remoteproc/sun60i_e902_rproc.c`
  - `drivers/watchdog/sunxi_wdt.c`
- Missing or unapplied files/fragments:
  - `drivers/pinctrl/sunxi/pinctrl-sun60i-a733-r.c`

## Defconfig capabilities

| Capability | Source defconfig | Integration defconfig | Active `.config` |
|---|---:|---:|---:|
| `A733 cpufreq-dt` | yes | yes | yes |
| `Sun8i thermal + SID nvmem` | yes | yes | yes |
| `AXP8191 I2C/regulator stack` | yes | yes | yes |
| `AIC8800 SDIO modules` | yes | yes | yes |

The active `.config` is local build state. Reproducible integration depends on the checked-in defconfig, which may lag it.

## Integration build artifacts (`a733-v7.4`)

- `kernels/a733-v7.4/arch/arm64/boot/Image`: 20,761,088 bytes; modified 2026-12-23T18:20+02:00
- `kernels/a733-v7.4/arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dtb`: 38,115 bytes; modified 2026-12-23T22:52+02:00

## Debug build artifacts (experimental)

- `kernels/a733-debug/arch/arm64/boot/Image`: missing
- `kernels/a733-debug/arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dtb`: missing
- Artifact presence and timestamps only prove a local build output exists; they do not prove the image was booted successfully.

## Current Device Tree declarations

| Declaration | Source repository | Integration tree | Debug tree |
|---|---:|---:|---:|
| `mmc1 enabled` | yes | yes | no |
| `AXP8191 node (`x-powers,axp8191`)` | yes | yes | no |
| `AXP DCDC3 (big CPU supply)` | yes | yes | no |
| `AXP DCDC5 (little CPU supply)` | yes | yes | no |
| `CPU OPP tables (`sun60i-a733-cpu-opp.dtsi`)` | yes | yes | no |
| `THS nvmem calibration reference` | yes | yes | no |
| `CPU thermal policy (70/80 passive)` | yes | yes | no |
| `R-TWI0 enabled` | yes | yes | no |
| `R-PIO PL supply declared` | no | no | no |

These rows describe DTS text only. They do not establish driver availability, electrical behavior, or hardware success. Subsystem guides record validated runtime steps.

## Uncommitted integration changes

### Integration `a733-v7.4`
- No source or integration changes outside documentation/generated artifacts.

### Linux v7.0
- No source or integration changes outside documentation/generated artifacts.

### Debug worktree
- No source or integration changes outside documentation/generated artifacts.

## Documentation contract

Permanent docs describe ownership, procedure, and the last recorded capability boundary. This generated file is the live evidence authority for source/integration parity, configuration, Git, artifact, DTS, and factory state; archived notes are intentionally excluded from current guidance.
