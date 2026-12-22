# Mainline U-Boot installed on the board (2026-12-22)

Follows [the first-boot record](2026-12-22-mainline-u-boot.md). With the owner's
approval, mainline U-Boot replaced the vendor U-Boot in the SD card's boot package.
boot0, BL31 and SCP are byte-identical to before.

## Card layout

| Sector | Content | SHA-256 |
|---|---|---|
| 24576 | vendor boot package (was empty) | `79daf99c1f9310dbfbab271a5e84a7471402588158db77114670f7ba1b490689` |
| 32800 | mainline boot package | `8f2d50eb2bd31c5a80bf4428dd1bbe189dbf40a9ed8361aa8fbc3a7e566c6963` |

The mainline package holds U-Boot `2027.01-rc4-ge93a81d2a7b0`, SHA-256
`d901f74abc1aa81c4e1c4970853b8efca564555063c9514676229934ec732235`.

The boot0 on the card (commit `a2322351`) is not the build analysed earlier. Its own
disassembly shows the same logic: `0x5d880` and `0x5d8a0` return the two package
sectors, the second being `0x6000` (24576), and the loop at `0x5d9d6` moves to the
next one when the magic or checksum is wrong. A package with a valid checksum that
then hangs does not trigger this.

## Changes since the first boot

- The watchdog starts before the boot script (16 s). Linux adopts it, so a hang while
  loading or early in Linux resets the board.
- `run fallback_uboot` clears the magic of the first package and resets, so boot0 takes
  the vendor one. It refuses when the second place holds no package.

## Results

- Rehearsed from RAM: an endless loop reset the board after 16.7 s; Linux 7.4 booted.
- First boot from the card: boot0, BL31 ("U-BOOT 64bit detected"), U-Boot, 8 GiB of DRAM,
  boot script, Linux 7.4 to login without input. GPU, NPU, decoder, Wi-Fi, Bluetooth
  driver and E902 present, no failed units. **Correction:** only the presence of the
  devices was checked. NPU jobs did not finish with this U-Boot, see below.
- OTA guard: a self-test trial booted and was promoted. A simulated failed trial booted
  the rollback set. The rollback set is again 7.2.9, which also booted.
- Ten starts in a row from the card, all to a login with no failed units on the six that
  were checked. The number of boot0 banners matches, so there were no hidden resets.

BL31 also prints an `opteed_fast` error and boot0 "dtb not found for scp"; both appear
with the vendor U-Boot too.

## NPU fault in this version

boot0 leaves bit 1 of the system control register `0x03000008` set, which keeps the
NPU's SRAM away from it. The vendor U-Boot clears it; this one did not, so every NPU job
timed out after 20 s. U-Boot patch 0019 clears it before starting the OS. The fixed
version is installed with the [open BL31](2026-12-22-open-bl31-kvm.md), which replaced
the package at sector 32800 described here.

Some restarts since this installation froze during shutdown until the watchdog reset the
board; the boot0 banner count above does not show that. The cause was a Linux serial
driver bug, not U-Boot. See the [open BL31 record](2026-12-22-open-bl31-kvm.md).

## Not tested

- The switch to the vendor package at sector 24576 (`run fallback_uboot` with a package
  present).
- USB, network and eMMC boot, which this U-Boot does not enable.

## Going back

From the U-Boot prompt: `run fallback_uboot`. If U-Boot does not start, write the backup
with the card in a PC, using the whole device:

```bash
sudo dd if=artifacts/boot-backups/board-20261212/mmcblk0-first-32MiB.bin of=/dev/sdX bs=1M count=32 conv=fsync
```

The backup (SHA-256 `ae99c684d6839399edde7f7bdc8619d162b89852fc9dfcda500e44cb76e5d010`)
equalled the card just before installation.

UART: `artifacts/logs/uart/a733-uart-mainline-uboot-flashed-20261222T163609Z.log`, `a733-uart-mainline-uboot-rehearse-20261222T163420Z.log`.
