#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
#
# Stage the guarded A733 OTA update directly onto a mounted SD rootfs.

set -euo pipefail

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
WORKSPACE_DIR=$(CDPATH= cd -- "$PROJECT_DIR/../.." && pwd)
KERNEL_DIR=${KERNEL_DIR:-"$WORKSPACE_DIR/kernels/a733-v7.4"}
ROOT_MOUNT=
DISK=
CHECK_ONLY=0
EXPECTED_UUID=6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf
ROLLBACK_MODULE_DIR=${A733_ROLLBACK_MODULE_DIR:-}
ROLLBACK_METADATA_DIR=${A733_ROLLBACK_METADATA_DIR:-}
MARKER_SECTOR=65520
PARTITION_START=65536
DTB=sun60i-a733-orangepi-4-pro.dtb

usage() {
	cat <<EOF
Usage: deploy-a733-ota-offline.sh --root MOUNTPOINT --device DISK [options]

Stage a one-shot A733 kernel/DTB trial on an SD card mounted on this host.
The running board must be shut down and its root partition mounted read-write.
The script checks the root UUID, partition number/start, mount source, clear
OTA marker, Image/module vermagic, and rollback module pair before writing.

Options:
  --root MOUNTPOINT          Mounted root filesystem (required)
  --device DISK              Whole SD device, such as /dev/sdb (required)
  --expected-root-uuid UUID  Expected ext4 UUID
                             (default: $EXPECTED_UUID)
  --rollback-modules DIR     Directory containing modules matching /boot/Image
                             (auto-discovered under artifacts/tmp by default)
  --rollback-metadata DIR    Original rollback modules.order/builtin metadata
                             (default: retained release's installed directory)
  --check-only               Validate everything without modifying the card
                             (a read-only rootfs mount is allowed)
  -h, --help                 Show this help

After success, sync and unmount the card before reinstalling it in the board.
EOF
}

fail() {
	echo "A733 offline OTA: $*" >&2
	exit 1
}

while (($#)); do
	case "$1" in
	--root)
		(($# >= 2)) || fail "--root needs a path"
		ROOT_MOUNT=$2
		shift 2
		;;
	--device)
		(($# >= 2)) || fail "--device needs a path"
		DISK=$2
		shift 2
		;;
	--expected-root-uuid)
		(($# >= 2)) || fail "--expected-root-uuid needs a UUID"
		EXPECTED_UUID=$2
		shift 2
		;;
	--rollback-modules)
		(($# >= 2)) || fail "--rollback-modules needs a directory"
		ROLLBACK_MODULE_DIR=$2
		shift 2
		;;
	--rollback-metadata)
		(($# >= 2)) || fail "--rollback-metadata needs a directory"
		ROLLBACK_METADATA_DIR=$2
		shift 2
		;;
	--check-only)
		CHECK_ONLY=1
		shift
		;;
	-h|--help)
		usage
		exit 0
		;;
	*)
		usage >&2
		fail "unknown option: $1"
		;;
	esac
done

[[ -n $ROOT_MOUNT && -n $DISK ]] || {
	usage >&2
	fail "--root and --device are required"
}
[[ $EUID -eq 0 ]] || fail "run as root so the SD card and raw marker can be written"

for command in findmnt lsblk blkid modinfo strings mkimage depmod sha256sum dd od \
	awk paste xargs readlink install cmp python3 fdtget; do
	command -v "$command" >/dev/null 2>&1 || fail "required command not found: $command"
done

ROOT_MOUNT=$(readlink -e -- "$ROOT_MOUNT") || fail "root mountpoint does not exist"
DISK=$(readlink -e -- "$DISK") || fail "SD device does not exist"
[[ -b $DISK ]] || fail "$DISK is not a block device"
[[ $(lsblk -dnro TYPE "$DISK") == disk ]] || fail "$DISK is not a whole disk"

MOUNT_TARGET=$(findmnt -nro TARGET --target "$ROOT_MOUNT") ||
	fail "$ROOT_MOUNT is not a mountpoint"
[[ $(readlink -e -- "$MOUNT_TARGET") == "$ROOT_MOUNT" ]] ||
	fail "$ROOT_MOUNT is inside $MOUNT_TARGET; pass the exact root mountpoint"
[[ $(findmnt -nro FSTYPE --target "$ROOT_MOUNT") == ext4 ]] ||
	fail "root filesystem must be ext4"
# Check-only may run against a read-only root; a real stage needs read-write.
case ",$(findmnt -nro OPTIONS --target "$ROOT_MOUNT")," in
*,rw,*) ;;
*) ((CHECK_ONLY)) || fail "root filesystem is not mounted read-write" ;;
esac

ROOT_SOURCE=$(findmnt -nro SOURCE --target "$ROOT_MOUNT")
[[ -b $ROOT_SOURCE ]] || fail "mounted root source is not a block device: $ROOT_SOURCE"
ROOT_PART=$(readlink -e -- "$ROOT_SOURCE")
ROOT_PART_NAME=${ROOT_PART##*/}
ROOT_PART_DISK=$(lsblk -dnro PKNAME "$ROOT_PART")
[[ -n $ROOT_PART_DISK ]] || fail "cannot determine parent disk for $ROOT_PART"
[[ $(readlink -e -- "/dev/$ROOT_PART_DISK") == "$DISK" ]] ||
	fail "$ROOT_PART is not a partition of $DISK"
[[ $(lsblk -dnro PARTN "$ROOT_PART") == 1 ]] ||
	fail "root filesystem is not partition 1"
# The raw marker at sector 65520 is free only while partition 1 starts at
# 65536. The start and UUID checks below confirm that layout and the card.
[[ $(cat "/sys/class/block/$ROOT_PART_NAME/start") == "$PARTITION_START" ]] ||
	fail "partition 1 does not start at sector $PARTITION_START"
[[ $(blkid -s UUID -o value "$ROOT_PART") == "$EXPECTED_UUID" ]] ||
	fail "root UUID does not match expected A733 card UUID $EXPECTED_UUID"

"$SCRIPT_DIR/check-a733-build.py" "$KERNEL_DIR" >/dev/null ||
	fail "new build set failed validation"

# The OTA health gate depends on Wi-Fi. Refuse an unbootstrappable rootfs.
firmware_found=0
for firmware in fmacfw_8800d80_u02.bin fmacfw_8800d80_h_u02.bin fmacfw_8800d80.bin; do
	[[ -s $ROOT_MOUNT/lib/firmware/aic8800d80/$firmware ]] && firmware_found=1
done
((firmware_found)) || fail "AIC8800D80 firmware is missing from the rootfs"
[[ -s $ROOT_MOUNT/lib/firmware/regulatory.db ]] ||
	fail "regulatory.db is missing from the rootfs"

BOOT=$ROOT_MOUNT/boot
OTA=$BOOT/a733-ota
ROLLBACK=$OTA/rollback
TRIAL=$OTA/trial
for file in "$BOOT/boot.cmd" "$BOOT/boot.scr" "$BOOT/Image" \
	"$BOOT/dtb/allwinner/$DTB" "$SCRIPT_DIR/a733-ota-trial-boot.txt" \
	"$SCRIPT_DIR/a733-ota-commit.sh" "$SCRIPT_DIR/a733-ota-commit.service" \
	"$SCRIPT_DIR/aic8800-wifi-bringup.sh" "$SCRIPT_DIR/a733-sdio-clock.sh"; do
	[[ -f $file ]] || fail "required file not found: $file"
done
[[ ! -e $OTA/pending ]] || fail "an A733 OTA trial is already pending"

# Zero bytes mean no trial is armed. Any other value is a pending or attempted
# trial, and staging a second one would overwrite its files.
marker=$(dd if="$DISK" bs=512 skip="$MARKER_SECTOR" count=1 status=none |
	od -An -tu1 -N4 | xargs)
[[ $marker == "0 0 0 0" ]] || fail "raw OTA marker is not clear: $marker"

NEW_RELEASE=$(<"$KERNEL_DIR/include/config/kernel.release")
IMAGE=$KERNEL_DIR/arch/arm64/boot/Image
NEW_DTB=$KERNEL_DIR/arch/arm64/boot/dts/allwinner/$DTB
CORE=$KERNEL_DIR/drivers/net/wireless/aicsemi/aic8800/aic8800_core.ko
SDIO=$KERNEL_DIR/drivers/net/wireless/aicsemi/aic8800/aic8800_sdio.ko
for file in "$IMAGE" "$NEW_DTB" "$CORE" "$SDIO"; do
	[[ -f $file ]] || fail "new build artifact not found: $file"
done

image_release() {
	strings "$1" | awk '
/^Linux version / && !found {
	sub(/^Linux version /, "")
	sub(/ .*/, "")
	print
	found = 1
}
END { if (!found) exit 1 }
'
}

verify_module_pair() {
	local dir=$1 release=$2 expected=${3:-} module vermagic first_vermagic=
	for module in aic8800_core.ko aic8800_sdio.ko; do
		[[ -f $dir/$module ]] || fail "missing $module in $dir"
		vermagic=$(modinfo -F vermagic "$dir/$module")
		[[ $vermagic == "$release "* ]] ||
			fail "$module in $dir has vermagic '$vermagic', expected '$release'"
		[[ -z $expected || $vermagic == "$expected" ]] ||
			fail "$module in $dir has vermagic '$vermagic', expected full '$expected'"
		if [[ -n $first_vermagic && $vermagic != "$first_vermagic" ]]; then
			fail "module pair in $dir has different full vermagic"
		fi
		first_vermagic=$vermagic
	done
}

[[ $(image_release "$IMAGE") == "$NEW_RELEASE" ]] ||
	fail "new Image release does not match $NEW_RELEASE"
verify_module_pair "$(dirname -- "$CORE")" "$NEW_RELEASE"

ROLLBACK_RELEASE=$(image_release "$BOOT/Image")
# The rollback modules must match the retained Image's full vermagic, not only
# its release string, so the pair is compared against this value.
ROLLBACK_VERMAGIC=$("$SCRIPT_DIR/check-a733-build.py" --image "$BOOT/Image" --vermagic-only) ||
	fail "cannot infer rollback vermagic from the retained Image configuration"
[[ -n $ROLLBACK_RELEASE ]] || fail "cannot read release from $BOOT/Image"
[[ $ROLLBACK_RELEASE != "$NEW_RELEASE" ]] ||
	fail "trial and rollback Images have the same release string"
# Auto-discovery accepts a module pair only if every match is the same pair.
if [[ -z $ROLLBACK_MODULE_DIR ]]; then
	found_hashes=
	while IFS= read -r -d '' candidate_core; do
		candidate_dir=${candidate_core%/*}
		[[ -f $candidate_dir/aic8800_sdio.ko ]] || continue
		core_magic=$(modinfo -F vermagic "$candidate_core")
		sdio_magic=$(modinfo -F vermagic "$candidate_dir/aic8800_sdio.ko")
		[[ $core_magic == "$ROLLBACK_VERMAGIC" &&
		   $sdio_magic == "$ROLLBACK_VERMAGIC" ]] || continue
		hashes=$(sha256sum "$candidate_core" "$candidate_dir/aic8800_sdio.ko" |
			awk '{print $1}' | paste -sd: -)
		if [[ -z $ROLLBACK_MODULE_DIR ]]; then
			ROLLBACK_MODULE_DIR=$candidate_dir
			found_hashes=$hashes
		elif [[ $hashes != "$found_hashes" ]]; then
			fail "multiple different rollback module pairs match $ROLLBACK_RELEASE; specify --rollback-modules"
		fi
	done < <(find "$WORKSPACE_DIR/artifacts/tmp" -type f \
		-name aic8800_core.ko -print0 2>/dev/null)
fi
[[ -n $ROLLBACK_MODULE_DIR ]] ||
	fail "no modules matching rollback Image $ROLLBACK_RELEASE; supply --rollback-modules"
ROLLBACK_MODULE_DIR=$(readlink -e -- "$ROLLBACK_MODULE_DIR") ||
	fail "rollback module directory does not exist"
verify_module_pair "$ROLLBACK_MODULE_DIR" "$ROLLBACK_RELEASE" "$ROLLBACK_VERMAGIC"
ROLLBACK_METADATA_DIR=${ROLLBACK_METADATA_DIR:-"$ROOT_MOUNT/lib/modules/$ROLLBACK_RELEASE"}
for metadata in modules.order modules.builtin modules.builtin.modinfo; do
	[[ -s $KERNEL_DIR/$metadata ]] || fail "new build lacks $metadata"
	[[ -s $ROLLBACK_METADATA_DIR/$metadata ]] ||
		fail "rollback lacks $metadata; supply --rollback-metadata from its original build"
done

WORK=$(mktemp -d "${TMPDIR:-/tmp}/a733-offline-ota.XXXXXX")
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT
mkdir -p "$WORK/rollback-metadata"
for metadata in modules.order modules.builtin modules.builtin.modinfo; do
	cp "$ROLLBACK_METADATA_DIR/$metadata" "$WORK/rollback-metadata/$metadata"
	cmp -s "$ROLLBACK_METADATA_DIR/$metadata" "$WORK/rollback-metadata/$metadata" ||
		fail "rollback metadata snapshot failed: $metadata"
done

CURRENT_BOOTCMD=$WORK/boot.cmd.current
STAGED_BOOTCMD=$WORK/boot.cmd
cp "$BOOT/boot.cmd" "$CURRENT_BOOTCMD"
awk '
BEGIN { inserted = 0; managed = 0 }
$0 == "# A733 OTA trial guard (managed by deploy-a733-ota.sh)" { managed = 1 }
$0 == "load ${devtype} ${devnum} ${kernel_addr_r} ${prefix}Image" {
	print "# A733 OTA trial guard (managed by deploy-a733-ota.sh)"
	print "if test -e ${devtype} ${devnum} ${prefix}a733-ota/boot.scr; then"
	print "\tif load ${devtype} ${devnum} ${load_addr} ${prefix}a733-ota/boot.scr; then"
	print "\t\tsource ${load_addr}"
	print "\tfi"
	print "fi"
	inserted = 1
}
{ print }
END {
	if (managed)
		exit 40
	if (!inserted)
		exit 41
}
' "$CURRENT_BOOTCMD" > "$STAGED_BOOTCMD" && awk_status=0 || awk_status=$?
case $awk_status in
0) ;;
40)
	grep -Fq '${prefix}a733-ota/boot.scr' "$CURRENT_BOOTCMD" ||
		fail "boot.cmd has an OTA guard but does not load a733-ota/boot.scr"
	cp "$CURRENT_BOOTCMD" "$STAGED_BOOTCMD"
	;;
*) fail "unsupported boot.cmd; refusing to install the OTA guard" ;;
esac
mkimage -C none -A arm -T script -d "$STAGED_BOOTCMD" "$WORK/boot.scr" >/dev/null
mkimage -C none -A arm -T script -d "$SCRIPT_DIR/a733-ota-trial-boot.txt" \
	"$WORK/a733-ota-trial.scr" >/dev/null

install_atomic() {
	local source=$1 destination=$2 mode=${3:-0644}
	local directory temporary
	directory=$(dirname -- "$destination")
	mkdir -p "$directory"
	temporary=$directory/.${destination##*/}.new
	install -m "$mode" "$source" "$temporary"
	mv -f "$temporary" "$destination"
	cmp -s -- "$source" "$destination" || fail "copy verification failed: $destination"
}

echo "A733 offline OTA: rollback=$ROLLBACK_RELEASE trial=$NEW_RELEASE"
if ((CHECK_ONLY)); then
	echo "A733 offline OTA preflight passed; no card contents changed."
	exit 0
fi
echo "A733 offline OTA: saving current boot set and installing matching module pairs"

# The retained set is saved first. /boot/Image is never replaced here: the trial
# lives under a733-ota/trial, so a reset before the marker boots the retained set.
install_atomic "$BOOT/boot.cmd" "$ROLLBACK/boot.cmd"
install_atomic "$BOOT/boot.scr" "$ROLLBACK/boot.scr"
install_atomic "$BOOT/Image" "$ROLLBACK/Image"
install_atomic "$BOOT/dtb/allwinner/$DTB" "$ROLLBACK/$DTB"
(cd "$ROLLBACK" && sha256sum Image "$DTB") > "$WORK/rollback.SHA256SUMS"
install_atomic "$WORK/rollback.SHA256SUMS" "$ROLLBACK/SHA256SUMS"
install_atomic "$STAGED_BOOTCMD" "$BOOT/boot.cmd"
install_atomic "$WORK/boot.scr" "$BOOT/boot.scr"
install_atomic "$WORK/a733-ota-trial.scr" "$OTA/boot.scr"
install_atomic "$IMAGE" "$TRIAL/Image"
install_atomic "$NEW_DTB" "$TRIAL/$DTB"

install_atomic "$CORE" "$ROOT_MOUNT/lib/modules/$NEW_RELEASE/extra/aic8800_core.ko"
install_atomic "$SDIO" "$ROOT_MOUNT/lib/modules/$NEW_RELEASE/extra/aic8800_sdio.ko"
install_atomic "$ROLLBACK_MODULE_DIR/aic8800_core.ko" \
	"$ROOT_MOUNT/lib/modules/$ROLLBACK_RELEASE/extra/aic8800_core.ko"
install_atomic "$ROLLBACK_MODULE_DIR/aic8800_sdio.ko" \
	"$ROOT_MOUNT/lib/modules/$ROLLBACK_RELEASE/extra/aic8800_sdio.ko"
install_atomic "$CORE" "$ROOT_MOUNT/root/aic8800/aic8800_core.ko"
install_atomic "$SDIO" "$ROOT_MOUNT/root/aic8800/aic8800_sdio.ko"

install_atomic "$SCRIPT_DIR/a733-sdio-clock.sh" \
	"$ROOT_MOUNT/usr/local/sbin/a733-sdio-clock.sh" 0755
install_atomic "$SCRIPT_DIR/aic8800-wifi-bringup.sh" \
	"$ROOT_MOUNT/usr/local/sbin/aic8800-wifi-bringup.sh" 0755
install_atomic "$SCRIPT_DIR/a733-ota-commit.sh" \
	"$ROOT_MOUNT/usr/local/sbin/a733-ota-commit.sh" 0755
install_atomic "$SCRIPT_DIR/a733-ota-commit.service" \
	"$ROOT_MOUNT/etc/systemd/system/a733-ota-commit.service"
mkdir -p "$ROOT_MOUNT/etc/systemd/system/multi-user.target.wants"
ln -sfn ../a733-ota-commit.service \
	"$ROOT_MOUNT/etc/systemd/system/multi-user.target.wants/a733-ota-commit.service"

# Convert build-tree ordering to the installed kernel/ path convention.
# Builtin lists/modinfo must come from the matching build, never empty stubs.
for metadata in modules.order modules.builtin modules.builtin.modinfo; do
	for flavor in trial rollback; do
		if [[ $flavor == trial ]]; then
			source=$KERNEL_DIR/$metadata
			release=$NEW_RELEASE
		else
			source=$WORK/rollback-metadata/$metadata
			release=$ROLLBACK_RELEASE
		fi
		if [[ $metadata == modules.order ]]; then
			awk '{ sub(/\.o$/, ".ko"); if ($0 !~ /^kernel\//) $0 = "kernel/" $0; print }' "$source" > "$WORK/$flavor.modules.order"
			source=$WORK/$flavor.modules.order
		fi
		install_atomic "$source" "$ROOT_MOUNT/lib/modules/$release/$metadata"
	done
done
depmod -b "$ROOT_MOUNT" "$NEW_RELEASE"
depmod -b "$ROOT_MOUNT" "$ROLLBACK_RELEASE"

cat > "$WORK/manifest.txt" <<EOF
rollback_release=$ROLLBACK_RELEASE
rollback_image_sha256=$(sha256sum "$BOOT/Image" | awk '{print $1}')
rollback_core_sha256=$(sha256sum "$ROLLBACK_MODULE_DIR/aic8800_core.ko" | awk '{print $1}')
rollback_sdio_sha256=$(sha256sum "$ROLLBACK_MODULE_DIR/aic8800_sdio.ko" | awk '{print $1}')
trial_release=$NEW_RELEASE
trial_image_sha256=$(sha256sum "$IMAGE" | awk '{print $1}')
trial_dtb_sha256=$(sha256sum "$NEW_DTB" | awk '{print $1}')
trial_core_sha256=$(sha256sum "$CORE" | awk '{print $1}')
trial_sdio_sha256=$(sha256sum "$SDIO" | awk '{print $1}')
EOF
for metadata in modules.order modules.builtin modules.builtin.modinfo; do
	for flavor in rollback trial; do
		if [[ $flavor == trial ]]; then release=$NEW_RELEASE; else release=$ROLLBACK_RELEASE; fi
		hash=$(sha256sum "$ROOT_MOUNT/lib/modules/$release/$metadata" | awk '{print $1}')
		printf '%s_%s_sha256=%s\n' "$flavor" "$metadata" "$hash" >> "$WORK/manifest.txt"
	done
done
install_atomic "$WORK/manifest.txt" "$TRIAL/manifest.txt"
(cd "$TRIAL" && sha256sum Image "$DTB") > "$WORK/SHA256SUMS"
install_atomic "$WORK/SHA256SUMS" "$TRIAL/SHA256SUMS"
(cd "$TRIAL" && sha256sum -c SHA256SUMS)

sync
printf '1' > "$OTA/.pending.new"
mv -f "$OTA/.pending.new" "$OTA/pending"
# Make the pending file durable before arming the independent raw marker.
sync
dd if=/dev/zero of="$WORK/marker" bs=512 count=1 status=none
printf '\247\063\001\132' | dd of="$WORK/marker" conv=notrunc status=none
# If the marker cannot be written, drop the pending file and clear the sector.
if ! dd if="$WORK/marker" of="$DISK" bs=512 seek="$MARKER_SECTOR" count=1 \
	conv=fsync,notrunc status=none; then
	rm -f "$OTA/pending"
	dd if=/dev/zero of="$DISK" bs=512 seek="$MARKER_SECTOR" count=1 \
		conv=fsync,notrunc status=none || true
	fail "failed to write the raw OTA trial marker; pending state cleared"
fi
sync

echo "A733 offline OTA staged; trial boots once, rollback is selected on the next reset."
echo "A kernel hang requires manual reset; this guard is not a watchdog."
echo "Release: $NEW_RELEASE"
echo "Manifest: $TRIAL/manifest.txt"
echo "Unmount the SD card cleanly before reinstalling it in the board."
