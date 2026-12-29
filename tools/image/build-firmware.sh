#!/usr/bin/env bash
# First stage, TF-A and U-Boot with the setup screen, in one file for card sector 16.
. "$(dirname "$0")/common.sh"
need git make curl aarch64-linux-gnu-gcc mkimage bison flex swig dtc

say "compiler for the RAM training program (ARC)"
fetch "$ARC_URL" "$WORK/dl/arc.tar.xz"
[ -d "$WORK/arc" ] || { mkdir -p "$WORK/arc" && tar -xf "$WORK/dl/arc.tar.xz" -C "$WORK/arc"; }
ARC_BIN=$(dirname "$(find "$WORK/arc" -name arc-linux-gcc -print -quit)")

say "sources"
patched_tree "$WORK/src/first-stage" "$UBOOT_URL" "$UBOOT_BASE" "$REPO/bootloader/patches/first-stage"
patched_tree "$WORK/src/u-boot" "$UBOOT_URL" "$UBOOT_BASE" "$REPO/bootloader/patches/mainline-u-boot"
patched_tree "$WORK/src/tf-a" "$TFA_URL" "$TFA_BASE" "$REPO/bootloader/patches/tf-a"

say "TF-A"
make -C "$WORK/src/tf-a" -j"$JOBS" PLAT=sun60i_a733 DEBUG=0 CROSS_COMPILE=aarch64-linux-gnu- bl31
cp "$WORK/src/tf-a/build/sun60i_a733/release/bl31.bin" "$OUT/bl31.bin"

say "first stage (for the 8 GB board only)"
O=$WORK/first-stage
(
	cd "$WORK/src/first-stage"
	export ARCH=arm CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_ARC=arc-linux- PATH="$ARC_BIN:$PATH"
	make O="$O" orangepi_4_pro_defconfig
	# the same settings as the first stage that was tested on the board
	./scripts/config --file "$O/.config" -e SPL_ATF -e A733_RAM_TEST -d SPL_FIT_IMAGE_TINY
	make O="$O" olddefconfig
	make O="$O" -j"$JOBS" BL31="$OUT/bl31.bin" spl/sunxi-spl.bin
)

say "U-Boot"
O=$WORK/u-boot
(
	cd "$WORK/src/u-boot"
	export ARCH=arm CROSS_COMPILE=aarch64-linux-gnu-
	make O="$O" orangepi_4_pro_defconfig a733-setup.config
	make O="$O" olddefconfig
	make O="$O" -j"$JOBS"
)

say "one file for the card"
F=$WORK/fit
mkdir -p "$F"
cp "$OUT/bl31.bin" "$F/"
cp "$O/u-boot.dtb" "$F/"
# without boot0, U-Boot reads the RAM size from this word of its own header
python3 -I - "$O/u-boot.bin" "$F/u-boot-8g.bin" <<'PY'
import struct, sys
d = bytearray(open(sys.argv[1], "rb").read())
d[0x4f8:0x4fc] = struct.pack("<I", 8192)
open(sys.argv[2], "wb").write(d)
PY
cp "$HERE/u-boot.its" "$F/"
(cd "$F" && mkimage -q -E -B 0x200 -f u-boot.its u-boot.itb)
python3 -I - "$O/../first-stage/spl/sunxi-spl.bin" "$F/u-boot.itb" "$OUT/firmware.bin" <<'PY'
import sys
spl, fit = (open(p, "rb").read() for p in sys.argv[1:3])
gap = (240 - 16) * 512
assert spl[4:12] == b"eGON.BT0" and len(spl) <= gap, "unexpected first stage"
data = spl + bytes(gap - len(spl)) + fit
# sector 16 onwards; the setup screen keeps its settings from sector 16384
assert len(data) <= (16384 - 16) * 512, "firmware too big"
open(sys.argv[3], "wb").write(data)
PY
sha256sum "$OUT/firmware.bin"
