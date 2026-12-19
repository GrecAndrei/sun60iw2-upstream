<!-- GENERATED: scripts/refresh-documentation.py; do not edit manually. -->
# Live project state

This is an evidence report generated from the workspace. It records source and artifact state, not hardware-success claims.

Refresh with `python3 scripts/refresh-documentation.py`; verify with `python3 scripts/refresh-documentation.py --check`.

Guarded 7.2.9 clean-series board evidence is recorded in [the hardware trial](archive/2026-10-08-linux-7.2.9-hardware-trial.md). Hardware validation is artifact-specific; checkout rebuilds do not inherit earlier results.

## Workspace roles

| Path | Role | Observable state |
|---|---|---|
| `projects/sun60iw2-upstream/` | tracked source and generator repository | `feature/a733-usb3-proper`; source Git changes are intentionally omitted |
| `kernels/a733-v7.2.9/` | primary integration build (`a733-v7.2.9`; match exact payload to hardware evidence) | `debug/a733-v7.2.9` at `0dc6b3e03`; 0 working-tree change(s) |
| `kernels/mainline-v7/` | Linux v7.0 comparison / export tree | `base/mainline-v7.0-clean` at `028ef9c96`; 0 working-tree change(s) |
| `kernels/a733-debug/` | experimental worktree only | missing or not a Git checkout |
| `references/orangepi-vendor-linux-6.6/` | vendor reference tree | `orange-pi-6.6-sun60iw2` at `2ac08e8c7`; 0 working-tree change(s) |
| `projects/sun60iw2-upstream.wiki/` | canonical local wiki checkout | `master` at `9e67a04`; 0 working-tree change(s) |

The source checkout's revision and Git-change list are intentionally omitted: committing this generated file must not make it stale by changing the state it reports.

## Hardware evidence policy

The exact proven-working vendor image is primary evidence of shipped hardware behavior. Prefer its extracted DTB, binaries, firmware, bootloader, and runtime captures; vendor source is secondary and may not match the image or board. See [`guides/reverse-engineering.md`](guides/reverse-engineering.md).

## Repository organization

- Result: **PASS** — `Repository layout: PASS`

## Generated-source validation

- Result: **PASS** — 55/55 checks passed; 0 failed.

## Source/integration synchronization

Userspace installation files under `configs/` are not kernel inputs.

- Exact file matches: 50
- Integrated fragment checks: 2
- Different files: 6
- Missing integration files: 3
- Different source/integration files:
  - `arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dts`
  - `arch/arm64/boot/dts/allwinner/sun60i-a733.dtsi`
  - `configs/sun60iw2_defconfig -> arch/arm64/configs/sun60iw2_defconfig`
  - `drivers/phy/allwinner/Kconfig.a733`
  - `drivers/phy/allwinner/Makefile.a733`
  - `drivers/phy/allwinner/phy-sun60i-a733-dwc3-usb2.c`
- Missing or unapplied files/fragments:
  - `drivers/phy/allwinner/phy-sun60i-a733-serdes-usb3-profile.h`
  - `drivers/phy/allwinner/phy-sun60i-a733-serdes.c`
  - `include/dt-bindings/phy/phy-sun60i-a733-serdes.h`

## Defconfig capabilities

| Capability | Source defconfig | Integration defconfig | Active `.config` |
|---|---:|---:|---:|
| `A733 cpufreq-dt` | yes | yes | yes |
| `Sun8i thermal + SID nvmem` | yes | yes | yes |
| `AXP8191 I2C/regulator stack` | yes | yes | yes |
| `AIC8800 SDIO modules` | yes | yes | yes |

The active `.config` is local build state. Reproducible integration depends on the checked-in defconfig, which may lag it.

## Integration build artifacts (`a733-v7.2.9`)

- `kernels/a733-v7.2.9/arch/arm64/boot/Image`: 14,381,568 bytes; modified 2026-12-13T20:42+02:00
- `kernels/a733-v7.2.9/arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dtb`: 33,570 bytes; modified 2026-12-13T18:06+02:00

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
| `CPU thermal policy (70/90 passive)` | yes | yes | no |
| `R-TWI0 enabled` | yes | yes | no |
| `R-PIO PL supply declared` | no | no | no |

These rows describe DTS text only. They do not establish driver availability, electrical behavior, or hardware success. Subsystem guides record validated runtime steps.

## Uncommitted integration changes

### Integration `a733-v7.2.9`
- No source or integration changes outside documentation/generated artifacts.

### Linux v7.0
- No source or integration changes outside documentation/generated artifacts.

### Debug worktree
- No source or integration changes outside documentation/generated artifacts.

## Documentation contract

Permanent docs describe ownership, procedure, and the last recorded capability boundary. This generated file is the live evidence authority for source/integration parity, configuration, Git, artifact, DTS, and factory state; archived notes are intentionally excluded from current guidance.
