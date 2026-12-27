#!/bin/bash
# Put back the mainline boot files that flash-vendor-for-dump.sh saved.
set -euo pipefail

. "$(dirname -- "$0")/a733-card-check.sh"

PART=${PART:-/dev/mmcblk0p1}
MNT=${MNT:-/mnt/sun60i-a733-rootfs}
BK="$MNT/boot/mainline-backup"
DTB=sun60i-a733-orangepi-4-pro.dtb

a733_check_uuid "$PART"
sudo mkdir -p "$MNT"
sudo mount "$PART" "$MNT"
trap 'sync; sudo umount "$MNT"' EXIT
a733_check_no_trial "$PART" "$MNT"

# Check the whole backup first, so a missing file cannot leave a mixed /boot.
for file in Image "$DTB" "dtb-allwinner-$DTB" boot.cmd boot.scr orangepiEnv.txt; do
	sudo test -s "$BK/$file" || { echo "Missing backup file: $BK/$file" >&2; exit 1; }
done

sudo cp -a "$BK/Image" "$MNT/boot/Image"
sudo cp -a "$BK/$DTB" "$MNT/boot/$DTB"
sudo cp -a "$BK/dtb-allwinner-$DTB" "$MNT/boot/dtb/allwinner/$DTB"
sudo cp -a "$BK/boot.cmd" "$BK/boot.scr" "$BK/orangepiEnv.txt" "$MNT/boot/"
trap - EXIT
sync
sudo umount "$MNT"
echo RESTORED_MAINLINE_OK
