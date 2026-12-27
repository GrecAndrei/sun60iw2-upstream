#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
#
# Apply the A733 SMHC1 clock setting after the AIC8800 runtime driver exists.
#
# Older kernels left SMHC1 on sys24M (12 MHz effective SDIO). Prefer the
# kernel-managed clock when debugfs confirms a usable SDIO rate; do not
# override a working CCU configuration. The guarded legacy workaround below
# accepts only its original known register value.

set -eu

DEVMEM=${DEVMEM:-/usr/bin/devmem}
SDIO_IOS=${A733_SDIO_IOS:-/sys/kernel/debug/mmc1/ios}
# SMHC1 clock register. DEFAULT is the reset value, a 24 MHz module clock that
# gives 12 MHz SDIO. TARGET selects the 400 MHz output divided by 4 (100 MHz).
REG=0x02002d10
DEFAULT=0x80000000
TARGET=0x81000003

log()
{
	echo "a733-sdio-clock: $*" > /dev/kmsg 2>/dev/null || true
	echo "a733-sdio-clock: $*"
}

# The early rootfs Wi-Fi hook may precede systemd's debugfs mount. Make the
# normal diagnostic view available before considering the legacy override.
if [ "$SDIO_IOS" = /sys/kernel/debug/mmc1/ios ] && [ ! -r "$SDIO_IOS" ] &&
   [ -d /sys/kernel/debug ]; then
	mount -t debugfs -o nosuid,nodev,noexec debugfs /sys/kernel/debug 2>/dev/null || true
fi

# A rate of 25 MHz or more means the kernel already drives SDIO faster than the
# legacy 12 MHz, so the register is left alone.
if [ -r "$SDIO_IOS" ]; then
	actual_hz=$(awk '$1 == "actual" && $2 == "clock:" { print $3; exit }' "$SDIO_IOS")
	case "$actual_hz" in
	''|*[!0-9]*) ;;
	*)
		if [ "$actual_hz" -ge 25000000 ]; then
			log "using kernel-managed SDIO clock $actual_hz Hz; no register override"
			exit 0
		fi
		;;
	esac
fi

[ -x "$DEVMEM" ] || {
	log "missing devmem at $DEVMEM"
	exit 1
}

current=$($DEVMEM "$REG" 32)
case "$current" in
"$TARGET")
	log "SMHC1 already uses the 100 MHz module clock"
	exit 0
	;;
"$DEFAULT")
	$DEVMEM "$REG" 32 "$TARGET"
	actual=$($DEVMEM "$REG" 32)
	[ "$actual" = "$TARGET" ] || {
		log "SMHC1 clock readback is $actual, expected $TARGET"
		exit 1
	}
	log "SMHC1 switched to the 100 MHz module clock"
	;;
*)
	log "refusing unexpected SMHC1 register value $current"
	exit 1
	;;
esac
