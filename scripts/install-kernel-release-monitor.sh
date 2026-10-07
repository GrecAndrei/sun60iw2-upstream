#!/usr/bin/env bash
# Install the notification-only monitor for the current host user, never the board.
set -euo pipefail
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
command -v python3 >/dev/null
command -v notify-send >/dev/null || {
	printf 'Install the trusted distro package providing notify-send first.\n' >&2
	exit 1
}
systemctl --user show-environment >/dev/null
libexec="$HOME/.local/libexec/a733"
units="$HOME/.config/systemd/user"
backup="${XDG_STATE_HOME:-$HOME/.local/state}/a733-kernel-monitor/backup-$(date -u +%Y%m%dT%H%M%S)"
mkdir -p "$libexec" "$units" "$backup"
for destination in "$libexec/check-kernel-releases.py" \
	"$units/a733-kernel-release-monitor.service" "$units/a733-kernel-release-monitor.timer"; do
	if [[ -e "$destination" ]]; then
		cp -p "$destination" "$backup/$(basename -- "$destination")"
	fi
done
install -m 755 "$script_dir/check-kernel-releases.py" "$libexec/check-kernel-releases.py"
for suffix in service timer; do
	install -m 644 "$script_dir/a733-kernel-release-monitor.$suffix" "$units/"
done
systemctl --user daemon-reload
systemctl --user enable --now a733-kernel-release-monitor.timer
systemctl --user start a733-kernel-release-monitor.service
systemctl --user list-timers a733-kernel-release-monitor.timer --no-pager
printf 'Installed daily notification-only monitor. Logs: journalctl --user -u a733-kernel-release-monitor.service\n'
