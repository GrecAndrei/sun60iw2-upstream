# Mainline U-Boot first boot on the A733 (2026-12-22)

Mainline U-Boot proper runs on the Orange Pi 4 Pro and boots Linux to a login
prompt. It was started from the vendor U-Boot. **Nothing was flashed**: boot0,
BL31, SCP and the installed vendor U-Boot are unchanged.

## Source

- Base `901903cd41243df6d3c0a724cfe50d504e87ec3b` (2027.01-rc4), tip
  `7ef6f4e64cd4caf3ab1a91526e8834822e2ae45a`, tree
  `284bf39ba7c36d2ce288db0cb8425a48adbfb027`.
- The 16 patches are in `bootloader/patches/mainline-u-boot/`. A clean `git am`
  replay gives the same tree. Patches 1-10 come from the U-Boot mailing list and
  keep their authors.

## Results

1. **First attempt** (Dec 19 build): console, SoC, model and 8 GiB of DRAM, then
   a stop in `initr_binman()`. The build has no SPL, so it has no binman image
   node. Fixed by disabling `CONFIG_BINMAN_FDT`.
2. **Chainloaded build** (`9c4a4db756c6`, sha256
   `50f181fbd7c4d66b9be0c81798b0fc07b2421712660230f7298f512ff5ff961c`): prompt,
   BL31 window reserved `no-map`, SD card in 4-bit High Speed at 50 MHz, ext4
   listing, and `reset`.
3. **Linux boot** with the same build and no input: distro boot ran the existing
   `/boot/boot.scr` and started kernel `7.2.9-a733-next-20261222T123138-00084-g8318359abedf`.
   8 CPUs, systemd `running`, no failed units, Wi-Fi up.
   `/proc/device-tree/chosen/u-boot,version` reads `2027.01-rc4-g9c4a4db756c6`.
4. **Boot-package build** (`7ef6f4e64cd4`, sha256
   `157bdad50f959c4b0e42c910b268d633289d39fca01c9549fb7ab75703380c60`), run from
   RAM: it was loaded at `0x4a000000`, `0x2000` was written to its header at
   `0x4f8` as boot0 would, and a 4 KiB trampoline entered it with x0-x3 zero. It
   found 8 GiB from the header and reached the prompt with the SD card working.

## boot0 header

Read with `md.l 0x4a000000 0x190` from the running vendor U-Boot:

| Offset | Value | Field in `struct spare_boot_data_head` |
|---|---|---|
| `0x4ec` | `0x8020` | boot package start sector (32800) |
| `0x4f4` | `0x144000` | boot package size |
| `0x4f8` | `0x2000` | DRAM size in MiB (8 GiB) |

So boot0 does pass the DRAM size. Without it, a flashed build would have used the
128 MiB fallback.

## Not tested

- Flashing. The boot package has not been repacked, and boot0's handling of this
  item (header magic and checksum) is unproven.
- Entry straight from boot0 and BL31 at power-on.
- Networking, USB, eMMC and environment storage are not enabled.
- U-Boot does not start the watchdog itself. The tests armed it from the vendor
  U-Boot.

BL31 still enters U-Boot at EL1, so KVM remains unavailable.

## UART evidence (`artifacts/logs/uart/`)

| Log | sha256 |
|---|---|
| `a733-uart-mainline-uboot-20261222T124722Z.log` (binman stop) | `57abb1be8d494d523fda39144f608ab08dbc8617818012919118571b464ae1ad` |
| `a733-uart-mainline-uboot-20261222T124828Z.log` (prompt) | `f15976423aac345fb4679640dd68d9774ef1ff7f6ccb86413b3562924490d260` |
| `a733-uart-mainline-uboot-linux-20261222T124933Z.log` (Linux) | `b724edb6e3bcbef0796636238a2eaf18327216907f17525088d4985a4fd59776` |
| `a733-uart-mainline-uboot-flashsim-20261222T125222Z.log` (boot-package build) | `afdd0b6d65f49627ecb04e4cc11e466d998780770b6e89d0f600c1b0615ba7aa` |
