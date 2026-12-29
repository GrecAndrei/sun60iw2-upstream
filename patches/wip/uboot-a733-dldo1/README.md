# DLDO1 set to 3.3 V by the posted A733 U-Boot series

Sent by the owner on 2026-12-29 with `send-reply.sh now`, message ID `20261229094728.1023531-1-alex092lap@gmail.com`.

## What is wrong

D'Silva's U-Boot series (ozlabs:533459, and the branch `upstream-v3-core-bringup` at `32a54a0203d` of
`github.com/InfernoEmbedded/u-boot`) sets `CONFIG_AXP_DLDO1_VOLT=3300` for the Orange Pi 4 Pro. DLDO1 is VCC-EFUSE,
a 1.8 V supply. **Do not run that SPL or U-Boot on the board unchanged.**

## Evidence

- Schematic v1.3.2, page "POWER AXP318": DLDO1 1.8 V to VCC-EFUSE.
- Vendor device tree (`vendor-6.6.dts` from the Armbian 26.11 image, sha256 `72fbad69c6b69a88…`): `sid@3006000` has
  `sid-supply` = `dldo1` and `voltage` = 0x708.
- Register 0x34 reads 0x0d (1.8 V) on the running board. The vendor boot0 in the emulator never writes it.
- D'Silva's Linux board file v4 has `vcc-efuse` at 1.8 V; up to v3 it had `vcc-sd` at 3.3 V.
- The posted SPL in `scripts/emulate-a733-spl.py`, PMIC preloaded from the board: `W 34 1c`. Built with a stub
  instead of the RAM training firmware; the supplies are set before the RAM. Not run on the board.

## Safe build for a first run

Branch `test/silva-uboot` (worktree `artifacts/worktrees/uboot-silva`): `v2027.01` main at `901903cd`, the series
ozlabs:533459 with its RAM training patches replaced by v2 (ozlabs:539962, which has Daniel Golle's fixes), and
the two patches here: `0001` repairs my merge of the two build-rule hunks, `0002` leaves DLDO1, DCDC3 and DCDC5 alone.

- SPL: `artifacts/builds/uboot-silva-safe-spl/sunxi-spl.bin`, SHA-256 `c2599a79fa029dff00540303b3f21c9c42d84998c71943f08f67f1471bd7703f`. ARC compiler:
  kernel.org crosstool gcc 15.2.0 in `artifacts/build-tools/arc-gcc`.
- Emulator, PMIC preloaded from the running board: nine supply registers written, none changes its value.
- The emulator does not run the training firmware, and cannot follow their return to USB mode (an `eret` into
  AArch32). On the board the second may fail; a power cycle recovers.
- Not run on the board. Order: the look-only image first (it also shows what the PMIC holds after a cold start),
  then `sunxi-fel spl` with this SPL, and read the RAM size on the serial console. Do not load U-Boot proper with
  it: it looks for the moved SPL header at another address than our `sunxi-fel` uses.
