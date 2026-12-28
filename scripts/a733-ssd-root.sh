#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
#
# First program after the kernel (init=/usr/local/sbin/a733-ssd-root on the
# card). It continues with the system on the NVMe drive, or with the one on
# the card when the drive is not usable or its system did not come up twice.
#
# /boot stays on the card, because U-Boot cannot read the drive. The card is
# at /mnt/card in the drive's system.

SSD_UUID=c2880d30-71d0-41e0-9ff4-61f2e506d1ab
NEW=/mnt/ssd
TRIES=/boot/a733-ssd-tries	# removed by a733-ssd-root-ok.service
PATH=/usr/sbin:/usr/bin:/sbin:/bin

log()
{
	echo "a733-ssd-root: $*" > /dev/kmsg
}

use_card()
{
	log "$*; using the card"
	umount "$NEW/boot" "$NEW" 2>/dev/null
	umount /proc 2>/dev/null
	exec /sbin/init
}

find_ssd()
{
	for part in /dev/nvme[0-9]n1p[0-9]; do
		[ -b "$part" ] || continue
		[ "$(blkid -p -s UUID -o value "$part")" = "$SSD_UUID" ] || continue
		echo "$part"
		return 0
	done
	return 1
}

mount -t proc proc /proc
grep -qw 'a733.root=card' /proc/cmdline && use_card "asked on the command line"
[ -e /boot/a733-use-card ] && use_card "/boot/a733-use-card exists"

tries=$(cat "$TRIES" 2>/dev/null)
case "$tries" in ''|0) tries=0 ;; 1) ;; *) use_card "the drive's system failed twice" ;; esac

i=0
until ssd=$(find_ssd); do
	[ "$i" -lt 50 ] || use_card "no drive"
	i=$((i + 1))
	sleep 0.1
done

e2fsck -p "$ssd" > /dev/kmsg 2>&1
[ $? -lt 4 ] || use_card "the file system on $ssd needs a manual check"
mount -t ext4 -o noatime "$ssd" "$NEW" || use_card "cannot mount $ssd"
[ -x "$NEW/sbin/init" ] && [ -d "$NEW/boot" ] && [ -d "$NEW/mnt/card" ] ||
	use_card "no complete system on $ssd"

echo $((tries + 1)) > "$TRIES" || use_card "cannot write $TRIES"
sync

umount /proc
mount --move /dev "$NEW/dev" && cd "$NEW" && pivot_root . mnt/card || {
	mount --move "$NEW/dev" /dev 2>/dev/null
	cd /
	use_card "cannot change the root"
}
mount --bind /mnt/card/boot /boot
echo "a733-ssd-root: continuing on $ssd" > /dev/kmsg
exec chroot . /sbin/init < /dev/console > /dev/console 2>&1
