#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
    printf 'Run as root, for example: sudo %s\n' "$0" >&2
    exit 1
fi

# The rule grants the desktop user who ran sudo, not root, access to the UART.
owner="${SUDO_USER:-}"
if [[ -z "$owner" || "$owner" == root ]]; then
    printf 'Run through sudo from the desktop user session so the rule can grant that user access.\n' >&2
    exit 1
fi
if [[ ! "$owner" =~ ^[a-z_][a-z0-9_-]*\$?$ ]] || ! getent passwd "$owner" >/dev/null; then
    printf 'Refusing invalid invoking user: %s\n' "$owner" >&2
    exit 1
fi

serial="${A733_UART_SERIAL:-5958005183}"
if [[ ! "$serial" =~ ^[[:alnum:]_-]+$ ]]; then
    printf 'Refusing invalid USB serial value.\n' >&2
    exit 1
fi
rule_path=/etc/udev/rules.d/99-a733-uart-console.rules

cat >"$rule_path" <<EOF
# Local A733 debug UART: stable adapter identity, user-only access, no modem probing.
SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="55d3", ATTRS{serial}=="$serial", OWNER="$owner", GROUP="uucp", MODE="0600", ENV{ID_MM_DEVICE_IGNORE}="1"
EOF

# Re-trigger only an adapter that is already present, so access applies without
# unplugging it.
udevadm control --reload-rules
if [[ -e /dev/ttyACM0 ]]; then
    udevadm trigger --action=change --subsystem-match=tty --sysname-match=ttyACM0
    udevadm settle
fi

printf 'Installed %s for user %s and adapter serial %s.\n' "$rule_path" "$owner" "$serial"
if [[ -e /dev/ttyACM0 ]]; then
    stat -c 'Device access: %A %U:%G %n' /dev/ttyACM0
fi
