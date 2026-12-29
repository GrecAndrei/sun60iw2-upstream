#!/usr/bin/env bash
# Put firmware and system into one image file. Run with sudo, after the build scripts.
. "$(dirname "$0")/common.sh"
[ "$(id -u)" = 0 ] || die "run with sudo"
need sfdisk mkfs.ext4 xz
R=$WORK/rootfs
[ -s "$OUT/firmware.bin" ] && [ -e "$R/boot/boot.scr" ] || die "build firmware and rootfs first"
IMG=$OUT/a733-orangepi4pro-8gb.img
START=65536	# sectors: firmware and the setup screen's settings are below
MIB=$(( $(du -sm --apparent-size "$R" | cut -f1) * 115 / 100 + 700 ))
rm -f "$IMG" "$IMG.xz"
truncate -s $(( START * 512 + MIB * 1024 * 1024 )) "$IMG"
echo "label: dos
start=$START, type=83" | sfdisk -q "$IMG"
# fills the file system straight from the folder; no loop device needed
mkfs.ext4 -q -F -L a733_root -E offset=$(( START * 512 )) -d "$R" "$IMG" "${MIB}M"
dd if="$OUT/firmware.bin" of="$IMG" bs=512 seek=16 conv=notrunc status=none
xz -T0 -3 -k "$IMG"
(cd "$OUT" && sha256sum "${IMG##*/}" "${IMG##*/}.xz" | tee SHA256SUMS)
