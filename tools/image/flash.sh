#!/usr/bin/env bash
# Write the image to an SD card or USB stick. Everything on it is lost.
# usage: sudo ./flash.sh IMAGE[.xz] /dev/sdX
set -euo pipefail
die() { echo "error: $*" >&2; exit 1; }
[ $# = 2 ] || die "usage: flash.sh IMAGE[.xz] /dev/sdX"
img=$1 dev=$2
[ "$(id -u)" = 0 ] || die "run with sudo"
[ -r "$img" ] || die "no such image"
[ -b "$dev" ] || die "$dev is not a disk"
[ "$(lsblk -dno TYPE "$dev")" = disk ] || die "give the whole disk, not a partition"
[ "$(lsblk -dno RM "$dev")" = 1 ] || [ "$(lsblk -dno TRAN "$dev")" = usb ] || [[ $dev == /dev/mmcblk* ]] ||
	die "$dev does not look like a card or a stick"
lsblk -no MOUNTPOINTS "$dev" | grep -qx '/\|/boot\|/home' && die "$dev holds this computer's system"
lsblk -o NAME,SIZE,MODEL,LABEL,MOUNTPOINTS "$dev"
read -r -p "Erase $dev completely? Type its name again: " again
[ "$again" = "$dev" ] || die "not confirmed"
lsblk -nro MOUNTPOINTS "$dev" | sed '/^$/d' | xargs -r umount
case $img in *.xz) xzcat "$img" ;; *) cat "$img" ;; esac | dd of="$dev" bs=4M conv=fsync status=progress
sync
echo "Done. Put it in the board and switch on."
