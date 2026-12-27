#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Capture two actual Zink pipelines on ARM64 lavapipe; only compile on BXM.
set -euo pipefail
[[ $(uname -m) == x86_64 && $# == 7 ]] || {
	echo 'usage (x86_64): replay-bxm.sh SCENE_BUNDLE {assets|assets-static} A733_PREFIX TEST_SHIM_DIR ARM64_FOSSILIZE_BUILD ARM64_LOADER12_LIBDIR NEW_LOG_DIR' >&2
	exit 1
}
here=$(dirname "$(realpath -e "$0")")
bundle=$(realpath -e "$1"); profile=$2; prefix=$(realpath -e "$3")
shim=$(realpath -e "$4"); fossil=$(realpath -e "$5"); loader=$(realpath -e "$6")
out=$(realpath -m "$7")
[[ $profile == assets || $profile == assets-static ]]
[[ -d $bundle/$profile && -x $bundle/terrain3d-arm64 &&
   -f $shim/src/imagination/drm-shim/libpowervr_noop_drm_shim.so &&
   -x $fossil/cli/fossilize-replay && -r $fossil/layer/VkLayer_fossilize.json &&
   -r $loader/libvulkan.so.1.2.162 ]]
mkdir -- "$out"
mkdir -- "$out/front" "$out/capture"
base=(--rm --read-only --network none --cap-drop ALL --user "$(id -u):$(id -g)"
      --tmpfs /tmp:rw,mode=1777)
docker run "${base[@]}" -v "$here:/src:ro" -v "$out/front:/out" powervr-lab:trixie \
	aarch64-linux-gnu-gcc -std=c11 -Wall -Wextra -Werror -O2 -shared -fPIC \
	/src/replay-capture-loader.c -ldl -pthread -o /out/libvulkan.so.1

# No shim or render node in the capture container.
docker run "${base[@]}" -v "$prefix:/opt/a733-pvr:ro" -v "$bundle:/scene:ro" \
	-v "$fossil/layer:/layer:ro" -v "$out/front:/front:ro" -v "$loader:/v12:ro" \
	-v "$out/capture:/capture" -e PROFILE="$profile" powervr-lab:a733-relief-lavapipe-arm64 sh -ec '
	export HOME=/tmp XDG_RUNTIME_DIR=/tmp LP_NUM_THREADS=1 ZINK_DESCRIPTORS=lazy
	export ZINK_DEBUG=compact,noshobj,nobgc,nopc
	P=/opt/a733-pvr
	timeout 120 qemu-aarch64 -E LIBGL_ALWAYS_SOFTWARE=1 -E MESA_LOADER_DRIVER_OVERRIDE=zink \
		-E GALLIUM_DRIVER=zink -E VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json \
		-E VK_LAYER_PATH=/layer -E VK_INSTANCE_LAYERS=VK_LAYER_fossilize \
		-E FOSSILIZE=1 -E FOSSILIZE_DUMP_SYNC=1 -E FOSSILIZE_DUMP_PATH=/capture/scene \
		-E MESA_SHADER_CACHE_DISABLE=true "$P/probe-runtime/ld-linux-aarch64.so.1" \
		--inhibit-cache --library-path "/front:/v12:/layer:$P/lib:$P/probe-runtime:/usr/lib/aarch64-linux-gnu" \
		/scene/terrain3d-arm64 software "/scene/$PROFILE" water /capture/shot.ppm 1 -44
' > "$out/capture.log" 2>&1
grep -q 'software capture: exposing' "$out/capture.log"
grep -q 'zink .*llvmpipe' "$out/capture.log"
archives=("$out/capture/"*.foz)
[[ ${#archives[@]} == 1 && -s ${archives[0]} ]]

# No scene executable, capture frontend or 1.2 loader in the replay container.
docker run "${base[@]}" -v "$prefix:/opt/a733-pvr:ro" -v "$shim:/shim:ro" \
	-v "$fossil/cli:/cli:ro" -v "$out/capture:/capture:ro" powervr-lab:trixie sh -ec '
	export HOME=/tmp PCO_DEBUG_PRINT=vs,fs,stats PCO_COLOR=off
	P=/opt/a733-pvr
	timeout 60 qemu-aarch64 -E LD_PRELOAD=/shim/src/imagination/drm-shim/libpowervr_noop_drm_shim.so \
		-E VK_DRIVER_FILES=$P/share/vulkan/icd.d/powervr_mesa_icd.aarch64.json \
		-E PVR_SHIM_DEVICE_BVNC=36.56.104.183 -E PVR_SHIM_ENHANCEMENTS=35421 \
		-E PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 -E MESA_SHADER_CACHE_DISABLE=true \
		"$P/probe-runtime/ld-linux-aarch64.so.1" --inhibit-cache \
		--library-path "$P/lib:$P/probe-runtime:/usr/lib/aarch64-linux-gnu" \
		/cli/fossilize-replay --device-index 0 --num-threads 1 --loop 1 /capture/*.foz
' > "$out/compiler.log" 2> "$out/replay.log"
grep -q 'deviceID: 0x36104183' "$out/replay.log"
grep -q 'Playing back 2 graphics pipelines took' "$out/replay.log"
# The replay log decides the result: a skipped or failed pipeline fails the run.
if grep -Eq 'Graphics pipeline .*skipping|Failed to create graphics pipeline|Fossilize ERROR' "$out/replay.log"; then
	exit 1
fi
for stage in VS FS; do
	[[ $(grep -h -c "^$stage shader:" "$out/compiler.log" "$out/replay.log" | awk '{s+=$1}END{print s}') == 2 ]]
done
grep -hE '^(VS|FS) shader:' "$out/compiler.log" "$out/replay.log"
echo 'Two portable Zink graphics pipelines compiled on the .183 fixture (no submission).'
