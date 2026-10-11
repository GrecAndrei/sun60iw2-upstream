#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Controlled USB2 initialization after PID1 arms the proven watchdog.
set -eu

[ "$(findmnt -nro UUID /)" = 6d825ed9-0f6c-4e1f-b0f2-fe855fe127cf ]
[ "$(cat /sys/class/watchdog/watchdog0/state)" = active ]
[ "$(cat /sys/class/watchdog/watchdog0/timeout)" = 16 ]
[ "$(systemctl show -p RuntimeWatchdogUSec --value)" = 15s ]

# Block initial host0 probing until host1 is ready. Legacy DTBs lack the
# independently verified socket VBUS supply and must remain host1-only.
for pair in 4101000:ehci-platform 4101400:ohci-platform; do
	address=${pair%:*}
	driver=${pair#*:}
	device=/sys/bus/platform/devices/$address.usb
	[ -d "$device" ] || continue
	if [ -e "$device/driver" ]; then
		[ "$(basename "$(readlink -f "$device/driver")")" = "$driver" ]
		continue
	fi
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

if [ ! -e /sys/firmware/devicetree/base/soc/phy@4100400/usb0_vbus-supply ]; then
	echo 'a733-usb-host: host1 ready; legacy host0 remains blocked'
	exit 0
fi

# Keep sysfs probe writes out of this supervisor: a driver probe can block.
# The OTA guard only recovers at the next reset; it is not itself a watchdog.
python3 - <<'PY'
from pathlib import Path
import os
import subprocess

for address, driver in (("4101000", "ehci-platform"),
                        ("4101400", "ohci-platform")):
    device = Path("/sys/bus/platform/devices") / (address + ".usb")
    link = device / "driver"
    if link.exists():
        if link.resolve().name != driver:
            raise RuntimeError("unexpected host0 driver")
        continue
    if (device / "driver_override").read_text().strip() != "a733-usb-host0-blocked":
        raise RuntimeError("foreign host0 driver override")
    code = ("from pathlib import Path; Path(" + repr(str(device / "driver_override"))
            + ").write_text('\\n'); Path("
            + repr("/sys/bus/platform/drivers/" + driver + "/bind")
            + ").write_text(" + repr(address + ".usb") + ")")
    child = subprocess.Popen(["python3", "-c", code])
    try:
        result = child.wait(timeout=10)
    except subprocess.TimeoutExpired:
        child.kill()
        print("a733-usb-host: probe timed out; requesting recovery reboot", flush=True)
        subprocess.Popen(["systemctl", "reboot", "--no-block"])
        os._exit(1)
    if result or not link.exists() or link.resolve().name != driver:
        raise RuntimeError("host0 binding failed")
PY
echo 'a733-usb-host: host0 and host1 ready'
