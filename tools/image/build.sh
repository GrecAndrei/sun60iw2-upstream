#!/usr/bin/env bash
# Build everything. Run as yourself; it asks for sudo for the two steps that need it.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
"$here/build-firmware.sh"
"$here/build-kernel.sh"
sudo --preserve-env=A733_WORK,JOBS "$here/build-rootfs.sh"
sudo --preserve-env=A733_WORK "$here/make-image.sh"
