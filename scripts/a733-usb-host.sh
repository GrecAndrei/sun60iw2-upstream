#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Controlled host1 bring-up after PID1 has armed the proven watchdog.
set -eu

[ "$(findmnt -nro UUID /)" = 6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf ]
[ "$(cat /sys/class/watchdog/watchdog0/state)" = active ]
[ "$(cat /sys/class/watchdog/watchdog0/timeout)" = 16 ]
[ "$(systemctl show -p RuntimeWatchdogUSec --value)" = 15s ]

# PHY0 OTG/host routing is not validated. Also support the initial trial DTB,
# where host0 is declared enabled but was deliberately never bound.
for address in 4101000 4101400; do
	device=/sys/bus/platform/devices/$address.usb
	[ -d "$device" ] || continue
	[ ! -e "$device/driver" ]
	case "$(cat "$device/driver_override")" in
	''|'(null)'|a733-usb-trial-blocked|a733-usb-host0-blocked) ;;
	*) echo "foreign host0 driver override" >&2; exit 1 ;;
	esac
	printf '%s\n' a733-usb-host0-blocked > "$device/driver_override"
done

for module in phy_sun4i_usb ehci_platform ohci_platform sd_mod usb_storage; do
	modprobe "$module"
done
[ "$(basename "$(readlink -f /sys/bus/platform/devices/4200000.usb/driver)")" = ehci-platform ]
[ "$(basename "$(readlink -f /sys/bus/platform/devices/4200400.usb/driver)")" = ohci-platform ]
echo 'a733-usb-host: host1 ready; host0 remains disabled'
