#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
#
# Checks shared by the scripts that write to an A733 SD card. Source this file.

# Root filesystem UUID of the development card.
A733_ROOT_UUID=6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf
# U-Boot keeps its trial state in this sector, below the first partition.
A733_MARKER_SECTOR=65520
A733_PARTITION_START=65536

a733_as_root() {
	if [[ $EUID -eq 0 ]]; then "$@"; else sudo "$@"; fi
}

# Refuse a partition that is not the root filesystem of the expected card.
a733_check_uuid() {
	local part=$1 expected=${2:-$A733_ROOT_UUID} actual

	actual=$(a733_as_root blkid -c /dev/null -s UUID -o value "$part") || actual=
	if [[ -z $actual || $actual != "$expected" ]]; then
		echo "Refusing $part: its UUID is '${actual:-unknown}', expected $expected" >&2
		return 1
	fi
}

# Refuse a card with an OTA trial in progress: new boot files would mix with it.
a733_check_no_trial() {
	local part=$1 root=$2 name parent marker

	if a733_as_root test -e "$root/boot/a733-ota/pending"; then
		echo "Refusing $part: an OTA trial is pending on it" >&2
		return 1
	fi
	name=$(basename -- "$(readlink -f -- "$part")")
	# On another layout this sector is not the marker, so leave it alone.
	[[ $(cat "/sys/class/block/$name/start" 2>/dev/null) == "$A733_PARTITION_START" ]] ||
		return 0
	parent=$(lsblk -dnro PKNAME "$part") || parent=
	if [[ -z $parent ]]; then
		echo "Refusing $part: cannot find the disk it is on" >&2
		return 1
	fi
	marker=$(a733_as_root dd if="/dev/$parent" bs=512 skip="$A733_MARKER_SECTOR" \
		count=1 status=none | od -An -tu1 -N4 | xargs) || marker=
	if [[ $marker != "0 0 0 0" ]]; then
		echo "Refusing $part: the OTA marker is not clear (${marker:-unreadable})" >&2
		return 1
	fi
}
