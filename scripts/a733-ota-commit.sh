#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
#
# Promote a one-shot A733 OTA trial only after the board has rejoined Wi-Fi.

set -eu

BOOT=/boot
OTA=$BOOT/a733-ota
DTB=sun60i-a733-orangepi-4-pro.dtb
TIMEOUT=${A733_OTA_HEALTH_TIMEOUT:-150}
case "$TIMEOUT" in
''|*[!0-9]*) echo "invalid OTA health timeout" >&2; exit 1 ;;
esac
# 150 s of polling stays below TimeoutStartSec=180 in a733-ota-commit.service.
[ "$TIMEOUT" -gt 0 ] && [ "$TIMEOUT" -le 150 ] || exit 1
MARKER_DEVICE=/dev/mmcblk0
MARKER_PARTITION=/sys/class/block/mmcblk0/mmcblk0p1/start
MARKER_SECTOR=65520

log()
{
	echo "a733-ota-commit: $*" | systemd-cat -t a733-ota-commit 2>/dev/null || true
	echo "a733-ota-commit: $*" > /dev/kmsg 2>/dev/null || true
}

healthy()
{
	wpa_cli -i wlan0 status 2>/dev/null | grep -qx 'wpa_state=COMPLETED' || return 1
	ip -4 addr show dev wlan0 scope global 2>/dev/null | grep -q 'inet ' || return 1
	ip route show default dev wlan0 2>/dev/null | grep -q '^default ' || return 1
}

# The marker is left set on purpose: U-Boot sees the unfinished trial on the
# next reset and loads the retained boot set.
rollback()
{
	log "trial did not become healthy; rebooting into rollback set"
	sync
	systemctl reboot --message='A733 OTA trial health check failed' || reboot
}

# The raw marker sits in the gap before the root partition. Its sector is only
# free while the partition starts at 65536, so the layout is checked before writing.
clear_marker()
{
	[ "$(findmnt -nrvo SOURCE -T /boot)" = /dev/mmcblk0p1 ] || return 1
	[ "$(cat "$MARKER_PARTITION")" = 65536 ] || return 1
	dd if=/dev/zero of="$MARKER_DEVICE" bs=512 seek="$MARKER_SECTOR" count=1 \
		conv=fsync,notrunc status=none
}

install_boot_set()
{
	boot_set=$1
	(cd "$boot_set" && sha256sum -c SHA256SUMS) || return 1
	install -m 0644 "$boot_set/Image" "$BOOT/.Image.a733-ota-new"
	mv -f "$BOOT/.Image.a733-ota-new" "$BOOT/Image"
	cmp -s "$boot_set/Image" "$BOOT/Image"
	for destination in "$BOOT/$DTB" "$BOOT/dtb/allwinner/$DTB"; do
		install -m 0644 "$boot_set/$DTB" "${destination}.a733-ota-new"
		mv -f "${destination}.a733-ota-new" "$destination"
		cmp -s "$boot_set/$DTB" "$destination"
	done
}

promote()
{
	# Never clear the rollback guard for an incomplete or corrupted trial.
	[ "$(awk -F= '$1 == "trial_release" { print $2 }' "$OTA/trial/manifest.txt")" = "$(uname -r)" ] || return 1
	names="core sdio"
	! grep -q '^trial_fdrv_sha256=' "$OTA/trial/manifest.txt" || names=fdrv
	for name in $names; do
		module="/lib/modules/$(uname -r)/extra/aic8800_${name}.ko"
		expected=$(awk -F= -v key="trial_${name}_sha256" '$1 == key { print $2 }' "$OTA/trial/manifest.txt")
		actual=$(sha256sum "$module" | awk '{ print $1 }')
		[ -n "$expected" ] && [ "$actual" = "$expected" ] || return 1
	done
	install_boot_set "$OTA/trial"

	# Persist all Image/DTB renames before disabling the raw rollback guard.
	# A reset before this sync completes still selects the retained boot set.
	sync
	clear_marker
	rm -f "$OTA/pending"
	sync
	log "trial promoted successfully"
}

# U-Boot marks its boots on the kernel command line: a733.ota_trial=1 for a
# trial, a733.ota_rollback=1 for the retained set. Other boots exit here.
case " $(cat /proc/cmdline 2>/dev/null) " in
*' a733.ota_rollback=1 '*)
	# A failed promotion may have replaced only part of the normal boot set.
	# Restore its retained pair before removing the raw rollback guard.
	install_boot_set "$OTA/rollback"
	sync
	clear_marker
	rm -f "$OTA/pending"
	sync
	log "rollback boot completed; cleared failed trial state"
	exit 0
	;;
*' a733.ota_trial=1 '*) ;;
*)
	exit 0
	;;
esac

[ -f "$OTA/pending" ] || exit 0

log "waiting up to ${TIMEOUT}s for Wi-Fi health"
elapsed=0
while [ "$elapsed" -lt "$TIMEOUT" ]; do
	if healthy; then
		case "$(uname -r)" in
		*-a733-pvr-lab*|*-a733-pvr-trial*)
			# Lab kernels are not promoted here; the rollback stays armed.
			log "PowerVR lab is online; leaving next-reset rollback armed"
			exit 0
			;;
		esac
		promote
		exit 0
	fi
	sleep 3
	elapsed=$((elapsed + 3))
done

rollback
