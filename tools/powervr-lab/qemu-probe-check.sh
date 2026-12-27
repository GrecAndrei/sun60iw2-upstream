#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Boot three isolated virt guests. No GPU model, disks, NICs, or host devices.
set -euo pipefail
[[ $# == 2 ]] || { echo "usage: $0 KUNIT_BUILD NEW_LOG_DIR" >&2; exit 2; }
kernel=$(realpath -e "$1")
image=$kernel/arch/arm64/boot/Image
# Only a build tagged as a QEMU test release may boot here.
case "$(<"$kernel/include/config/kernel.release")" in
*-pvr-qemu-test-only*) ;;
*) echo "refusing non-test build" >&2; exit 1 ;;
esac
tools=$(cd "$(dirname "$0")" && pwd)
mkdir "$2"
cd "$2"
qemu=(qemu-system-aarch64 -no-user-config -nodefaults -nic none -cpu max -m 1024)
"${qemu[@]}" -machine virt,dumpdtb=virt.dtb -display none
dtc -@ -I dts -O dtb -o missing.dtbo "$tools/qemu-missing-clocks.dtso"
fdtoverlay -i virt.dtb -o core-only.dtb missing.dtbo
node=/gpu@d100000
cp core-only.dtb disabled.dtb
fdtput -t s disabled.dtb "$node" status disabled
cp core-only.dtb no-ahb.dtb
phandle=$(fdtget -tx no-ahb.dtb "$node" clocks)
fdtput -tx no-ahb.dtb "$node" clocks "$phandle" "$phandle" "$phandle"
fdtput -ts no-ahb.dtb "$node" clock-names core mem sys

# Each variant breaks the GPU clocks differently and expects its own error.
for variant in core-only no-ahb disabled; do
	log=$variant.console
	timeout 90 "${qemu[@]}" -machine virt -accel tcg -nographic -serial stdio \
		-monitor none -no-reboot -kernel "$image" -dtb "$variant.dtb" \
		-append 'console=ttyAMA0 earlycon=pl011,0x9000000 kunit.enable=1 kunit.filter_glob=pvr_tests kunit_shutdown=reboot loglevel=8' >"$log" 2>&1
	grep -Fq 'Machine model: linux,dummy-virt' "$log"
	grep -Eq '^ok 1 pvr_tests[[:space:]]*$' "$log"
	if grep -Eq 'not ok|Kernel panic|Oops:|BUG:' "$log"; then exit 1; fi
	case "$variant" in
	core-only) grep -Fq 'd100000.gpu: error -EINVAL: missing GPU fabric clocks' "$log" ;;
	no-ahb) grep -Fq 'd100000.gpu: error -ENOENT: failed to get AHB clock' "$log" ;;
	disabled) if grep -Fq 'd100000.gpu:' "$log"; then exit 1; fi ;;
	esac
	echo "$variant: expected guest result"
done
sha256sum "$image" *.dtb > SHA256SUMS
