#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Assemble a disabled, local-only trial in a new regular directory; never deploy.
set -euo pipefail
export LC_ALL=C
die() { printf 'seal-lab: %s\n' "$*" >&2; exit 1; }
[[ $# == 5 ]] || die 'usage: seal-lab.sh KBUILD_OUT MODULE_STAGE MESA_STAGE FW_DIR NEW_OUTPUT'
here=$(cd "$(dirname "$0")" && pwd)
repo=$(realpath "$here/../..")
k=$(realpath -e "$1")
mods=$(realpath -e "$2")
mesa=$(realpath -e "$3/opt/a733-pvr")
fw=$(realpath -e "$4")
dest=$(realpath -m "$5")
boot=sun60i-a733-orangepi-4-pro
dt=$k/arch/arm64/boot/dts/allwinner/$boot-pvr-lab.dtb
node=/soc/gpu@1800000
blob=powervr/rogue_36.56.104.183_v1.fw
rel=$(cat "$k/include/config/kernel.release")
# Only the lab trial release name is accepted, and the GPU must stay disabled.
[[ $rel =~ ^7\.2\.9-a733-pvr-trial[-a-zA-Z0-9.+]*$ ]] || die 'not the lab trial release'
[[ $(fdtget -ts "$dt" "$node" status) == disabled ]] || die 'refusing enabled or absent GPU'
[[ $(fdtget -ts "$dt" "$node" compatible) == allwinner,sun60i-a733-gpu ]] || die 'wrong GPU'
[[ -d $(dirname "$dest") ]] || die 'output parent missing'
for src in "$k" "$mods" "$mesa" "$fw" "$repo"; do
	[[ $dest != "$src" && $dest != "$src/"* ]] || die 'output overlaps an input'
done
mkdir -m 755 "$dest" || die 'output must be new'
cd "$dest"
p=payload
root=$p/rootfs
lib=$root/opt/a733-pvr
view=ota-view
mkdir -p "$p"/{boot,info} "$root"/{opt,lib/modules} "$view"
install -m644 "$dt" "$k/arch/arm64/boot/Image" "$k/System.map" "$p/boot/"
install -m644 "$k/.config" "$p/boot/config"
rsync -a --exclude='/build' --exclude='/source' "$mods/lib/modules/$rel/" "$root/lib/modules/$rel/"
ko=lib/modules/$rel/kernel/drivers/gpu/drm/imagination/powervr.ko
cmp "$root/$ko" "$k/drivers/gpu/drm/imagination/powervr.ko"
expected_magic=$("$repo/scripts/check-a733-build.py" --image "$p/boot/Image" --vermagic-only)
[[ $(modinfo -F vermagic "$root/$ko" | xargs) == "$expected_magic" ]] || die 'vermagic differs'
modinfo -F firmware "$root/$ko" | grep -Fx "$blob" >/dev/null || die 'firmware name differs'
modprobe -d "$dest/$root" -S "$rel" --show-depends powervr |
	sed "s|^insmod $dest/$root/|insmod |" > "$p/info/powervr.depends"
grep -Fx "insmod $ko " "$p/info/powervr.depends" >/dev/null ||
	grep -Fx "insmod $ko" "$p/info/powervr.depends" >/dev/null || die 'no module load plan'
install -D -m644 "$fw/$blob" "$root/lib/firmware/$blob"
install -m644 "$fw/LICENSE.powervr" "$root/lib/firmware/powervr/"
# The firmware blob must match the reviewed SHA-256 exactly.
echo "1db1c399c17401d1f79d46c880db81c724d748c784d4639433b076aba2f9c0d2  $root/lib/firmware/$blob" | sha256sum -c -
rsync -a --exclude='/include' --exclude='pkgconfig/' --exclude='/share/wayland-protocols' \
	--exclude='/probe-runtime/libvulkan_powervr_mesa.so' "$mesa/" "$lib/"
icd=$lib/share/vulkan/icd.d/powervr_mesa_icd.aarch64.json
[[ $(jq -er .ICD.library_path "$icd") == /opt/a733-pvr/lib/libvulkan_powervr_mesa.so ]] || die 'wrong ICD path'
for elf in "$lib"/lib/{libvulkan_powervr_mesa.so,libgallium-*.so,libEGL.so.1,libgbm.so.1} \
	   "$lib"/probe-runtime/{ld-linux-aarch64.so.1,libvulkan.so.1} "$lib/share/a733-lab/pvr-smoke"; do
	[[ $(file -Lb "$elf") == *'ARM aarch64'* ]] || die "not arm64: $elf"
done
spirv-val "$lib/share/a733-lab/shader.comp.spv"
[[ -z $(find "$root" \( -iname '*drm_shim*' -o -name 'pvrsrvkm*' -o -name 'libVK_IMG*' \) -print -quit) ]] ||
	die 'mock or vendor component in payload'
# A link must stay inside the payload; an absolute or external one would reach
# the host filesystem once the bundle is unpacked there.
while IFS= read -r -d '' link; do
	target=$(realpath -e "$link") || die "broken link: $link"
	[[ $target == "$dest/$root/"* && $(readlink "$link") != /* ]] || die "external link: $link"
done < <(find "$root" -type l -print0)

# The stock OTA validator expects a canonical DTB name; only alias it in a
# private build view. Do not touch the original board build or any boot slot.
for file in include/config/kernel.release .config modules.order modules.builtin modules.builtin.modinfo \
	arch/arm64/boot/Image drivers/net/wireless/aicsemi/aic8800/{aic8800_core,aic8800_sdio}.ko; do
	install -D -m644 "$k/$file" "$view/$file"
done
install -D -m644 "$dt" "$view/arch/arm64/boot/dts/allwinner/$boot.dtb"
"$repo/scripts/check-a733-build.py" "$view" > "$p/info/ota-view.json"
install -m644 "$repo/patches/wip/powervr-a733-7.2.9.patch" "$p/info/"
install -m644 "$repo/docs/archive/2026-11-24-powervr-offline.md" "$p/info/"
printf '%s\n' 'Personal development bundle; not for redistribution or unattended deployment.' \
	'No GPU has been tested. Do not extract over a live filesystem.' \
	"Release: $rel" "Vermagic: $expected_magic" \
	'Kernel base: a476c017e70526441daf34f4446f6803d77286a8 plus included standalone patch.' \
	'Mesa: d31140da86c68e665afb20119f9248beab56c65b; headless private runtime is AArch64 Debian trixie.' \
	'Firmware: 8a58f81883f7be458daa34e418cc4079f995b279; see rootfs/lib/firmware/powervr/LICENSE.powervr.' \
	> "$p/info/BUILD.txt"
(
	cd "$p"
	find boot rootfs info -type l -printf '%p\t%l\n' | sort > SYMLINKS
	find boot rootfs info SYMLINKS -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
)
# The archive is built with fixed ownership and mtime, then extracted again and
# compared, so the sealed file is the one that was checked.
archive=a733-pvr-offline-lab.tar.zst
tar -C "$p" --sort=name --mtime=@0 --numeric-owner --owner=0 --group=0 -cf - . |
	zstd -q -T1 -6 -o "$archive"
mkdir verified
zstd -qd -c "$archive" | tar -C verified -xf -
cmp "$p/SHA256SUMS" verified/SHA256SUMS
(cd verified && sha256sum -c --quiet SHA256SUMS &&
	find boot rootfs info -type l -printf '%p\t%l\n' | sort | cmp SYMLINKS -)
sha256sum "$archive" | tee ARCHIVE.sha256
