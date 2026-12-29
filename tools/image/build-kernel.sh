#!/usr/bin/env bash
# Linux with the patches of this repository, and the small core's firmware.
. "$(dirname "$0")/common.sh"
need git make aarch64-linux-gnu-gcc bison flex bc clang ld.lld

P=$REPO/patches/wip/linux-v7.4
K=$WORK/src/linux
if [ ! -e "$K/.a733-done" ]; then
	rm -rf "$K"
	git clone -q --depth 1 --branch "$LINUX_TAG" "$LINUX_URL" "$K"
	while read -r patch; do
		case $patch in ''|'#'*) continue ;; esac
		git -C "$K" -c user.name=build -c user.email=build@localhost am -q "$P/$patch"
	done < "$P/series"
	touch "$K/.a733-done"
fi

export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION=
make -C "$K" sun60iw2_defconfig
make -C "$K" -j"$JOBS" Image modules dtbs
rm -rf "$OUT/kernel"
mkdir -p "$OUT/kernel"
make -C "$K" -s kernelrelease > "$OUT/kernel/release"
make -C "$K" INSTALL_MOD_PATH="$OUT/kernel/root" INSTALL_MOD_STRIP=1 modules_install
cp "$K/arch/arm64/boot/Image" "$K/arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dtb" "$OUT/kernel/"

say "firmware of the RISC-V core"
make -C "$REPO/tools/e902-firmware" OUT_DIR="$OUT/e902"
