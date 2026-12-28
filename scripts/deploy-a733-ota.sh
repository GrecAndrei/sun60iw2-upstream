#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
#
# Deploy a rebuilt A733 Image, board DTB, and AIC8800 modules over SSH.
# Kernel/DTB updates are one-shot trials: U-Boot records the attempt before
# booting them and automatically selects the retained boot set after a reset.

set -euo pipefail

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
KERNEL_DIR=${KERNEL_DIR:-"$PROJECT_DIR/../../kernels/a733-v7.4"}
HOST=${A733_HOST:-auto}
USER=${A733_USER:-root}
PORT=${A733_PORT:-22}
IDENTITY_FILE=${A733_IDENTITY_FILE:-"$HOME/.ssh/id_ed25519_a733"}
KNOWN_HOSTS=${A733_KNOWN_HOSTS:-"$PROJECT_DIR/../../artifacts/config/a733-known-hosts"}
HOST_KEY_ALIAS=${A733_HOST_KEY_ALIAS:-a733-board}
REBOOT=0
BUILD=0
SELF_TEST=0
ROLLBACK_MODULE_DIR=
ROLLBACK_METADATA_DIR=

usage() {
	cat <<'EOF'
Usage: deploy-a733-ota.sh [options]

Stage and verify the current A733 boot artifacts on the board.  A new
Image/DTB is booted once from a trial directory and promoted only after it
rejoins Wi-Fi.  If the trial fails, the next boot automatically uses the
retained Image/DTB.

Options:
  --host HOST       Board address, or auto to discover its DHCP lease (default)
  --user USER       SSH user (default: A733_USER or root)
  --port PORT       SSH port (default: A733_PORT or 22)
  --build           Build Image/DTBs and regenerate+build the AIC8800 modules
  --self-test        Trial-boot the current known-good Image/DTB
  --rollback-modules DIR  Supply the AIC8800 modules matching /boot/Image
  --rollback-metadata DIR Supply original rollback module-index input files
  --reboot          Reboot after a successful install
  -h, --help        Show this help

The script deliberately never stores an SSH password. Configure an SSH key for
unattended updates; otherwise ssh/scp will prompt normally.  The host key
is checked strictly against A733_KNOWN_HOSTS (default: workspace
artifacts/config/a733-known-hosts) under the alias A733_HOST_KEY_ALIAS
(default: a733-board); unknown keys are refused, never accepted.
EOF
}

while (($#)); do
	case "$1" in
	--host)
		(($# >= 2)) || { echo "--host needs a value" >&2; exit 2; }
		HOST=$2
		shift 2
		;;
	--user)
		(($# >= 2)) || { echo "--user needs a value" >&2; exit 2; }
		USER=$2
		shift 2
		;;
	--port)
		(($# >= 2)) || { echo "--port needs a value" >&2; exit 2; }
		PORT=$2
		shift 2
		;;
	--rollback-modules)
		(($# >= 2)) || { echo "--rollback-modules needs a path" >&2; exit 2; }
		ROLLBACK_MODULE_DIR=$2
		shift 2
		;;
	--rollback-metadata)
		(($# >= 2)) || { echo "--rollback-metadata needs a path" >&2; exit 2; }
		ROLLBACK_METADATA_DIR=$2
		shift 2
		;;
	--build)
		BUILD=1
		shift
		;;
	--self-test)
		SELF_TEST=1
		shift
		;;
	--reboot)
		REBOOT=1
		shift
		;;
	-h|--help)
		usage
		exit 0
		;;
	*)
		echo "unknown option: $1" >&2
		usage >&2
		exit 2
		;;
	esac
done

if ((SELF_TEST && BUILD)); then
	echo "--self-test and --build cannot be used together" >&2
	exit 2
fi

if ((BUILD)); then
	# Export first: it can make the integration tree dirty, which is part of
	# the kernel release string embedded in both Image and module vermagic.
	"$PROJECT_DIR/scripts/generate-aic8800-upstream.sh"
	"$PROJECT_DIR/scripts/export-aic8800-kernel-skeleton.sh" "$KERNEL_DIR"
	TRIAL_VERSION=${LOCALVERSION:--a733-trial-$(date -u +%Y%m%dT%H%M%S)}
	make -C "$KERNEL_DIR" -j"$(nproc)" ARCH=arm64 \
		CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION="$TRIAL_VERSION" Image dtbs modules
	LOCALVERSION="$TRIAL_VERSION" "$PROJECT_DIR/scripts/check-aic8800-skeleton.sh" "$KERNEL_DIR"
fi

"$SCRIPT_DIR/check-a733-build.py" "$KERNEL_DIR" >/dev/null

IMAGE=$KERNEL_DIR/arch/arm64/boot/Image
DTB=${A733_DTB:-$KERNEL_DIR/arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dtb}
# The Wi-Fi driver is AICSemi's aic8800_fdrv, or in older trees our own pair.
if grep -qs '^CONFIG_AIC8800_WLAN_SUPPORT=m' "$KERNEL_DIR/.config"; then
	WIFI_MODULES=("$KERNEL_DIR/drivers/net/wireless/aic/aic8800_fdrv/aic8800_fdrv.ko")
else
	WIFI_MODULES=("$KERNEL_DIR/drivers/net/wireless/aicsemi/aic8800/aic8800_core.ko"
		"$KERNEL_DIR/drivers/net/wireless/aicsemi/aic8800/aic8800_sdio.ko")
fi
CLOCK_HELPER=$PROJECT_DIR/scripts/a733-sdio-clock.sh
WIFI_BRINGUP=$PROJECT_DIR/scripts/aic8800-wifi-bringup.sh
TRIAL_BOOT_CMD=$PROJECT_DIR/scripts/a733-ota-trial-boot.txt
TRIAL_COMMIT=$PROJECT_DIR/scripts/a733-ota-commit.sh
TRIAL_SERVICE=$PROJECT_DIR/scripts/a733-ota-commit.service
REL=$(<"$KERNEL_DIR/include/config/kernel.release")

for artifact in "$IMAGE" "$DTB" "${WIFI_MODULES[@]}" "$CLOCK_HELPER" "$WIFI_BRINGUP" \
	"$TRIAL_BOOT_CMD" "$TRIAL_COMMIT" "$TRIAL_SERVICE"; do
	[[ -f $artifact ]] || {
		echo "missing artifact: $artifact" >&2
		exit 1
	}
done

command -v mkimage >/dev/null 2>&1 || {
	echo "mkimage is required to install the A733 OTA trial guard" >&2
	exit 1
}

# A module must carry the Image's release string as its vermagic; the kernel
# refuses a mismatched module at load time, so catch it before any upload.
for module in "${WIFI_MODULES[@]}"; do
	vermagic=$(modinfo -F vermagic "$module")
	[[ $vermagic == "$REL "* ]] || {
		echo "module/image release mismatch: ${module##*/}" >&2
		echo "  Image release:  $REL" >&2
		echo "  Module vermagic: $vermagic" >&2
		echo "Rebuild with --build before deploying." >&2
		exit 1
	}
done

if [[ $HOST == auto ]]; then
	HOST=$("$SCRIPT_DIR/find-a733-host.sh" --port "$PORT")
	echo "Discovered A733 at $HOST"
fi

# The pinned file is the only trust anchor: StrictHostKeyChecking=yes refuses
# any key that is not in it, so an unknown board is never accepted.
[[ -f $KNOWN_HOSTS ]] || {
	echo "pinned A733 host key file not found: $KNOWN_HOSTS" >&2
	echo "Set A733_KNOWN_HOSTS to the UART-verified known-hosts file." >&2
	exit 1
}
SSH=(ssh -i "$IDENTITY_FILE" -o IdentitiesOnly=yes -p "$PORT" \
	-o ConnectTimeout=10 -o HostKeyAlias="$HOST_KEY_ALIAS" -o UserKnownHostsFile="$KNOWN_HOSTS" \
	-o StrictHostKeyChecking=yes)
SCP=(scp -i "$IDENTITY_FILE" -o IdentitiesOnly=yes -P "$PORT" \
	-o ConnectTimeout=10 -o HostKeyAlias="$HOST_KEY_ALIAS" -o UserKnownHostsFile="$KNOWN_HOSTS" \
	-o StrictHostKeyChecking=yes)
TARGET=$USER@$HOST
# The UUID behind /boot identifies the development card, also when the running
# system is on the NVMe drive (a733-ssd-root.sh). Everything after this point
# writes /boot and /lib/modules, so any other card is refused before upload.
"${SSH[@]}" "$TARGET" 'test "$(findmnt -n -o UUID -T /boot)" = 6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf' || {
	echo "target root UUID is not the authorized A733 development card" >&2
	exit 1
}
REMOTE_STAGE=/tmp/a733-ota-$REL-$$
LOCAL_STAGE=$(mktemp -d "${TMPDIR:-/tmp}/a733-ota.XXXXXX")

cleanup() {
	"${SSH[@]}" "$TARGET" "rm -rf '$REMOTE_STAGE'" >/dev/null 2>&1 || true
	rm -rf "$LOCAL_STAGE"
}
trap cleanup EXIT

echo "Staging update on $TARGET"
# The running Image is copied before anything changes: a failed trial boots it.
# The remote half checks its hash again before it replaces the boot set.
"${SCP[@]}" "$TARGET:/boot/boot.cmd" "$LOCAL_STAGE/boot.cmd.current"
"${SCP[@]}" "$TARGET:/boot/Image" "$LOCAL_STAGE/rollback.Image"
"$SCRIPT_DIR/check-a733-build.py" --image "$LOCAL_STAGE/rollback.Image" --vermagic-only > "$LOCAL_STAGE/rollback.vermagic"
sha256sum "$LOCAL_STAGE/rollback.Image" | awk '{ print $1 }' > "$LOCAL_STAGE/rollback.image.sha256"
# Insert the OTA guard just before the normal Image load. awk exits 40 when the
# guard is already there (the file is kept as it is) and 41 when the anchor
# line is missing; any status other than 0 or 40 refuses the install.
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
' "$LOCAL_STAGE/boot.cmd.current" > "$LOCAL_STAGE/boot.cmd" || awk_status=$?
case ${awk_status:-0} in
0) ;;
40)
	grep -Fq '${prefix}a733-ota/boot.scr' "$LOCAL_STAGE/boot.cmd.current" || {
		echo "managed boot.cmd does not load the OTA guard" >&2; exit 1;
	}
	cp "$LOCAL_STAGE/boot.cmd.current" "$LOCAL_STAGE/boot.cmd"
	;;
*)
	echo "unsupported /boot/boot.cmd; refusing to install OTA guard" >&2
	exit 1
	;;
esac
mkimage -C none -A arm -T script -d "$LOCAL_STAGE/boot.cmd" "$LOCAL_STAGE/boot.scr" >/dev/null
mkimage -C none -A arm -T script -d "$TRIAL_BOOT_CMD" "$LOCAL_STAGE/a733-ota-trial.scr" >/dev/null
"${SSH[@]}" "$TARGET" "umask 077 && mkdir -p '$REMOTE_STAGE'"
"${SCP[@]}" "$IMAGE" "$DTB" "${WIFI_MODULES[@]}" "$CLOCK_HELPER" "$WIFI_BRINGUP" \
	"$TRIAL_COMMIT" "$TRIAL_SERVICE" "$LOCAL_STAGE/boot.cmd" "$LOCAL_STAGE/boot.scr" \
	"$LOCAL_STAGE/a733-ota-trial.scr" "$TARGET:$REMOTE_STAGE/"

# Each upload is compared by SHA-256 before the remote half is allowed to run.
verify_remote() {
	local file=$1
	local expected actual

	expected=$(sha256sum "$file" | awk '{print $1}')
	actual=$("${SSH[@]}" "$TARGET" "sha256sum '$REMOTE_STAGE/${file##*/}'" |
		awk '{print $1}')
	[[ $expected == "$actual" ]] || {
		echo "checksum mismatch: ${file##*/}" >&2
		exit 1
	}
}

verify_remote "$IMAGE"
verify_remote "$DTB"
for module in "${WIFI_MODULES[@]}"; do
	verify_remote "$module"
done
verify_remote "$CLOCK_HELPER"
verify_remote "$WIFI_BRINGUP"
verify_remote "$TRIAL_COMMIT"
verify_remote "$TRIAL_SERVICE"
verify_remote "$LOCAL_STAGE/boot.cmd"
verify_remote "$LOCAL_STAGE/boot.scr"
verify_remote "$LOCAL_STAGE/a733-ota-trial.scr"
"${SCP[@]}" "$LOCAL_STAGE/rollback.vermagic" "$LOCAL_STAGE/rollback.image.sha256" "$TARGET:$REMOTE_STAGE/"
verify_remote "$LOCAL_STAGE/rollback.vermagic"
verify_remote "$LOCAL_STAGE/rollback.image.sha256"
for metadata in modules.order modules.builtin modules.builtin.modinfo; do
	cp "$KERNEL_DIR/$metadata" "$LOCAL_STAGE/trial-$metadata"
	"${SCP[@]}" "$LOCAL_STAGE/trial-$metadata" "$TARGET:$REMOTE_STAGE/"
	verify_remote "$LOCAL_STAGE/trial-$metadata"
	if [[ -n $ROLLBACK_METADATA_DIR ]]; then
		[[ -s $ROLLBACK_METADATA_DIR/$metadata ]] || { echo "missing rollback $metadata" >&2; exit 1; }
		cp "$ROLLBACK_METADATA_DIR/$metadata" "$LOCAL_STAGE/rollback-$metadata"
		"${SCP[@]}" "$LOCAL_STAGE/rollback-$metadata" "$TARGET:$REMOTE_STAGE/"
		verify_remote "$LOCAL_STAGE/rollback-$metadata"
	fi
done

if [[ -n $ROLLBACK_MODULE_DIR ]]; then
	rollback_names=(aic8800_core.ko aic8800_sdio.ko)
	[[ ! -f $ROLLBACK_MODULE_DIR/aic8800_fdrv.ko ]] || rollback_names=(aic8800_fdrv.ko)
	for module in "${rollback_names[@]}"; do
		[[ -f $ROLLBACK_MODULE_DIR/$module ]] || { echo "missing rollback $module" >&2; exit 1; }
		cp "$ROLLBACK_MODULE_DIR/$module" "$LOCAL_STAGE/rollback-$module"
		"${SCP[@]}" "$LOCAL_STAGE/rollback-$module" "$TARGET:$REMOTE_STAGE/"
		verify_remote "$LOCAL_STAGE/rollback-$module"
	done
fi

echo "Checksums match; staging one-shot boot trial"
# Remote order: rollback snapshot, boot scripts, trial files and modules, then
# the pending file and the raw marker last. The marker is what arms a trial, so
# it is written only after every other file is in place.
"${SSH[@]}" "$TARGET" sh -s -- "$REMOTE_STAGE" "$REL" "$REBOOT" "$SELF_TEST" "$(basename "$DTB")" <<'REMOTE'
set -eu

stage=$1
release=$2
reboot_after=$3
self_test=$4
dtb=sun60i-a733-orangepi-4-pro.dtb
trial_dtb_src=${5:-$dtb}
ota=/boot/a733-ota
marker_device=/dev/mmcblk0
marker_partition=/sys/class/block/mmcblk0/mmcblk0p1/start
marker_sector=65520

install_atomic() {
	source=$1
	destination=$2
	mode=${3:-0644}
	directory=$(dirname "$destination")
	temporary=$directory/.${destination##*/}.new

	mkdir -p "$directory"
	install -m "$mode" "$source" "$temporary"
	mv -f "$temporary" "$destination"
	cmp -s "$source" "$destination" || { echo "copy verification failed: $destination" >&2; exit 1; }
}

read_marker() {
	dd if="$marker_device" bs=512 skip="$marker_sector" count=1 status=none |
		od -An -tu1 -N4 | tr -s ' ' | sed 's/^ //'
}

write_pending_marker() {
	marker_file="$ota/.raw-marker"
	dd if=/dev/zero of="$marker_file" bs=512 count=1 status=none || return 1
	printf '\247\063\001\132' | dd of="$marker_file" conv=notrunc status=none || return 1
	# Explicitly propagate errors: set -e is suppressed in an if ! function.
	dd if="$marker_file" of="$marker_device" bs=512 seek="$marker_sector" count=1 \
		conv=fsync,notrunc status=none || return 1
	rm -f "$marker_file"
}

if [ -e "$ota/pending" ]; then
	echo "an A733 OTA trial is already pending; refusing to replace it" >&2
	exit 1
fi
[ "$(cat "$marker_partition")" = 65536 ] || {
	echo "unexpected A733 root partition start; refusing raw trial marker" >&2
	exit 1
}
[ "$(read_marker)" = '0 0 0 0' ] || {
	echo "raw A733 trial marker is not clear; refusing to replace it" >&2
	exit 1
}

# Check rollback pairing before modifying any boot or module files.
[ "$(findmnt -n -o UUID -T /boot)" = 6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf ] || {
	echo "target root UUID is not the authorized A733 development card" >&2
	exit 1
}
[ "$(findmnt -nrvo SOURCE -T /boot)" = /dev/mmcblk0p1 ] || {
	echo "/boot is not on /dev/mmcblk0p1" >&2; exit 1;
}
[ "$(sha256sum /boot/Image | awk '{ print $1 }')" = "$(cat "$stage/rollback.image.sha256")" ] || {
	echo "retained Image changed during staging" >&2; exit 1;
}
expected_rollback_magic=$(cat "$stage/rollback.vermagic")
rollback_release=$(strings /boot/Image | awk '/^Linux version / && !found { print $3; found=1 } END { if (!found) exit 1 }')
if [ "$self_test" != 1 ] && [ "$rollback_release" = "$release" ]; then
	echo "trial and rollback release strings are identical; use a unique build release" >&2
	exit 1
fi
# True if the directory has all named modules, built for the retained Image.
modules_match() {
	match_dir=$1
	match_prefix=$2
	shift 2
	for match_name in "$@"; do
		match_file=$match_dir/${match_prefix}aic8800_$match_name.ko
		[ -f "$match_file" ] || return 1
		match_magic=$(modinfo -F vermagic "$match_file")
		[ "$match_magic" = "$expected_rollback_magic" ] || return 1
		case "$match_magic" in "$rollback_release "*) ;; *) return 1 ;; esac
	done
}
rollback_dir=
rollback_prefix=
rollback_names=
if [ -f "$stage/rollback-aic8800_fdrv.ko" ] || [ -f "$stage/rollback-aic8800_core.ko" ]; then
	rollback_prefix=rollback-
	set -- "$stage"
else
	modules=/lib/modules/$rollback_release
	set -- "$modules/extra" "$modules/kernel/drivers/net/wireless/aic/aic8800_fdrv" \
		"$modules/kernel/drivers/net/wireless/aicsemi/aic8800" /root/aic8800
fi
for directory in "$@"; do
	for names in fdrv "core sdio"; do
		# shellcheck disable=SC2086 # the names are split on purpose
		if [ -z "$rollback_dir" ] && modules_match "$directory" "$rollback_prefix" $names; then
			rollback_dir=$directory
			rollback_names=$names
		fi
	done
done
if [ -z "$rollback_dir" ] && [ -n "$rollback_prefix" ]; then
	echo "supplied rollback modules do not match retained Image's full vermagic" >&2; exit 1
fi
[ -n "$rollback_dir" ] || {
	echo "no matching rollback modules; supply --rollback-modules" >&2; exit 1;
}
trial_names="core sdio"
[ ! -f "$stage/aic8800_fdrv.ko" ] || trial_names=fdrv
[ "$self_test" != 1 ] || trial_names=$rollback_names
firmware_found=0
for firmware in fmacfw_8800d80_u02.bin fmacfw_8800d80_h_u02.bin fmacfw_8800d80.bin; do
	[ "$trial_names" = fdrv ] || [ ! -s "/lib/firmware/aic8800d80/$firmware" ] || firmware_found=1
done
[ "$trial_names" != fdrv ] || [ ! -s /lib/firmware/aic/aic8800d80/fmacfw_8800d80_u02.bin ] || firmware_found=1
[ "$firmware_found" = 1 ] && [ -s /lib/firmware/regulatory.db ] || {
	echo "Wi-Fi firmware or regulatory.db is missing" >&2; exit 1;
}

# Snapshot retained metadata before any module or boot changes. Fail closed
# rather than creating empty builtin lists or silently omitting module indexes.
mkdir -p "$stage/rollback-metadata"
for metadata in modules.order modules.builtin modules.builtin.modinfo; do
	[ -s "$stage/trial-$metadata" ] || { echo "new build lacks $metadata" >&2; exit 1; }
	metadata_source=/lib/modules/$rollback_release/$metadata
	[ ! -f "$stage/rollback-$metadata" ] || metadata_source=$stage/rollback-$metadata
	[ -s "$metadata_source" ] || {
		echo "rollback lacks $metadata; supply --rollback-metadata from its original build" >&2; exit 1;
	}
	cp "$metadata_source" "$stage/rollback-metadata/$metadata"
	cmp -s "$metadata_source" "$stage/rollback-metadata/$metadata" || exit 1
done

# Snapshot selected rollback modules before replacing any installed pair.
mkdir -p "$stage/rollback-modules"
for name in $rollback_names; do
	cp "$rollback_dir/${rollback_prefix}aic8800_$name.ko" "$stage/rollback-modules/aic8800_$name.ko"
done
install_atomic /boot/boot.cmd "$ota/rollback/boot.cmd"
install_atomic /boot/boot.scr "$ota/rollback/boot.scr"
install_atomic /boot/Image "$ota/rollback/Image"
install_atomic "/boot/dtb/allwinner/$dtb" "$ota/rollback/$dtb"
(cd "$ota/rollback" && sha256sum Image "$dtb" > SHA256SUMS && sha256sum -c SHA256SUMS)
install_atomic "$stage/boot.cmd" /boot/boot.cmd
install_atomic "$stage/boot.scr" /boot/boot.scr
install_atomic "$stage/a733-ota-trial.scr" "$ota/boot.scr"

if [ "$self_test" = 1 ]; then
	install_atomic /boot/Image "$ota/trial/Image"
	install_atomic "/boot/dtb/allwinner/$dtb" "$ota/trial/$dtb"
else
	install_atomic "$stage/Image" "$ota/trial/Image"
	install_atomic "$stage/$trial_dtb_src" "$ota/trial/$dtb"
fi

for name in $rollback_names; do
	install_atomic "$stage/rollback-modules/aic8800_$name.ko" "/lib/modules/$rollback_release/extra/aic8800_$name.ko"
done
if [ "$self_test" != 1 ]; then
	for name in $trial_names; do
		install_atomic "$stage/aic8800_$name.ko" "/lib/modules/$release/extra/aic8800_$name.ko"
	done
fi
trial_release=$release
[ "$self_test" != 1 ] || trial_release=$rollback_release
printf 'rollback_release=%s\ntrial_release=%s\n' "$rollback_release" "$trial_release" > "$ota/trial/manifest.txt"
for name in $trial_names; do
	hash=$(sha256sum "/lib/modules/$trial_release/extra/aic8800_${name}.ko" | awk '{ print $1 }')
	printf 'trial_%s_sha256=%s\n' "$name" "$hash" >> "$ota/trial/manifest.txt"
done
(cd "$ota/trial" && sha256sum Image "$dtb" > SHA256SUMS && sha256sum -c SHA256SUMS)
install_atomic "$stage/a733-sdio-clock.sh" /usr/local/sbin/a733-sdio-clock.sh 0755
install_atomic "$stage/aic8800-wifi-bringup.sh" /usr/local/sbin/aic8800-wifi-bringup.sh 0755
install_atomic "$stage/a733-ota-commit.sh" /usr/local/sbin/a733-ota-commit.sh 0755
install_atomic "$stage/a733-ota-commit.service" /etc/systemd/system/a733-ota-commit.service
systemctl daemon-reload
systemctl enable a733-ota-commit.service

for metadata in modules.order modules.builtin modules.builtin.modinfo; do
	for flavor in rollback trial; do
		if [ "$flavor" = trial ]; then
			[ "$self_test" != 1 ] || continue
			metadata_source=$stage/trial-$metadata
			metadata_release=$release
		else
			metadata_source=$stage/rollback-metadata/$metadata
			metadata_release=$rollback_release
		fi
		if [ "$metadata" = modules.order ]; then
			awk '{ sub(/\.o$/, ".ko"); if ($0 !~ /^kernel\//) $0 = "kernel/" $0; print }' "$metadata_source" > "$stage/$flavor.modules.order"
			metadata_source=$stage/$flavor.modules.order
		fi
		install_atomic "$metadata_source" "/lib/modules/$metadata_release/$metadata"
	done
done
for metadata in modules.order modules.builtin modules.builtin.modinfo; do
	for flavor in rollback trial; do
		if [ "$flavor" = trial ]; then metadata_release=$trial_release; else metadata_release=$rollback_release; fi
		hash=$(sha256sum "/lib/modules/$metadata_release/$metadata" | awk '{print $1}')
		printf '%s_%s_sha256=%s\n' "$flavor" "$metadata" "$hash" >> "$ota/trial/manifest.txt"
	done
done
if command -v depmod >/dev/null 2>&1; then
	depmod -a "$rollback_release"
	[ "$self_test" = 1 ] || depmod -a "$release"
fi
# With the system on the NVMe drive, the one on the card stays as a fallback
# and needs the same modules.
if mountpoint -q /mnt/card; then
	for metadata_release in "$rollback_release" "$trial_release"; do
		mkdir -p "/mnt/card/lib/modules/$metadata_release"
		cp -a "/lib/modules/$metadata_release/." "/mnt/card/lib/modules/$metadata_release/"
	done
fi
sync
printf '1' > "$ota/.pending.new"
mv -f "$ota/.pending.new" "$ota/pending"
sync
if ! write_pending_marker; then
	rm -f "$ota/pending"
	dd if=/dev/zero of="$marker_device" bs=512 seek="$marker_sector" count=1 \
		conv=fsync,notrunc status=none || true
	sync
	echo "failed to write raw A733 trial marker" >&2
	exit 1
fi
sync
echo "A733 OTA trial staged: $release"

if [ "$reboot_after" = 1 ]; then
	systemctl reboot || reboot
fi
REMOTE

echo "Staged trial on $TARGET (not yet hardware-validated)."
echo "Rollback is selected on the next reset; a hung kernel requires manual reset."
if ((REBOOT)); then
	echo "Reboot requested. Wait for the board to return before reconnecting."
else
	echo "Reboot when convenient, or rerun with --reboot."
fi
