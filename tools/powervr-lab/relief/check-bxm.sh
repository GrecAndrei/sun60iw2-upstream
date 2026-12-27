#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Compile both pipelines in the target ICD under QEMU; never use a submit mode.
set -euo pipefail
[[ $# == 4 ]] || { echo 'usage: check-bxm.sh ARM64_BUILD A733_PVR_PREFIX ARM64_NOOP_SHIM NEW_LOG_DIR' >&2; exit 1; }
build=$(realpath -e "$1")
prefix=$(realpath -e "$2")
shim=$(realpath -e "$3")
log=$(realpath -m "$4")
rt=$prefix/probe-runtime
[[ $(uname -m) == x86_64 ]] || { echo 'workstation replay only' >&2; exit 1; }
mkdir -- "$log"
python3 - "$prefix" "$log/icd.json" <<'PY'
import json
import sys
from pathlib import Path
prefix = Path(sys.argv[1])
icd = json.loads((prefix / "share/vulkan/icd.d/powervr_mesa_icd.aarch64.json").read_text())
assert icd["ICD"]["library_path"] == "/opt/a733-pvr/lib/libvulkan_powervr_mesa.so"
icd["ICD"]["library_path"] = str((prefix / "lib/libvulkan_powervr_mesa.so").resolve(strict=True))
Path(sys.argv[2]).write_text(json.dumps(icd) + "\n")
PY
run() {
	local variant=$1 bvnc=$2
	env -i PATH="$PATH" HOME="$log" PCO_DEBUG_PRINT=cs,vs,fs,stats \
		timeout 60 qemu-aarch64 -E "LD_PRELOAD=$shim" -E "VK_DRIVER_FILES=$log/icd.json" \
		-E "PVR_SHIM_DEVICE_BVNC=$bvnc" -E PVR_SHIM_ENHANCEMENTS=35421 \
		-E PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 -E MESA_SHADER_CACHE_DISABLE=true \
		-E PCO_COLOR=off \
		"$rt/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$rt:$prefix/lib" \
		"$build/relief" --pipeline-only "$build" "$variant"
}
for variant in direct tiled raster export raster-table export-table; do
	run "$variant" 36.56.104.183 > "$log/$variant.log" 2>&1
	grep -Fx 'BXM PIPELINES CREATED (no submission)' "$log/$variant.log"
done
rc=0
# A wrong BVNC must be refused: the run has to exit 1 with the .183 message.
run tiled 36.53.104.796 > "$log/wrong-bvnc.log" 2>&1 || rc=$?
[[ $rc == 1 ]] && grep -Fx 'no matching open Mesa BXM .183' "$log/wrong-bvnc.log"
