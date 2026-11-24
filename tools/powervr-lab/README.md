# powervr-lab: offline Mesa / smoke-test build for the A733 BXM lab

Reproducible no-GPU lab build of upstream Mesa `imagination` Vulkan +
pvr-smoke, inside a Debian trixie container. No devices, no privileged
containers, no host installs. Personal test artifacts only — not for
redistribution. All commands run from a shell at this repo root
(`projects/sun60iw2-upstream`).

See the [sealed set and observed results](RESULTS.md) for the exact
binary hashes and the difference between simulated and hardware results.

## Pinned inputs (network needed only on the first, cold run)

```bash
set -eu
M=${M:?set M to a new scratch directory you own}
mkdir -p "$M"/{dl,src,work}
# cold path only: fetch both archives into $M/dl (skip if cached)
#   https://gitlab.freedesktop.org/mesa/mesa/-/archive/d31140da86c68e665afb20119f9248beab56c65b/mesa-d31140da86c68e665afb20119f9248beab56c65b.tar.gz
#   https://gitlab.freedesktop.org/wayland/wayland-protocols/-/releases/1.50/downloads/wayland-protocols-1.50.tar.xz
printf '%s  %s\n' 41495c4feef2289515bae7d656199e7f12f84f25a61d103a34718e4ae39d44e0 "$M/dl/mesa-d31140da.tar.gz" | sha256sum -c -
printf '%s  %s\n' 4460c20cfcf68b994a5ee206ed15fc19ad312f16c96075186e83b0e3f4aa48a5 "$M/dl/wayland-protocols-1.50.tar.xz" | sha256sum -c -
```

## Source setup (once; after this every step is offline)

```bash
tar -xzf "$M/dl/mesa-d31140da.tar.gz" -C "$M/src" --strip-components=1
SNAP=${SNAP:-}          # optional: path to the snapshot's sources/mesa dir
[ -n "$SNAP" ] && diff -qr "$M/src/src/imagination" "$SNAP/src/imagination"
mkdir -p "$M/src/subprojects/packagecache"
cp "$M/dl/wayland-protocols-1.50.tar.xz" "$M/src/subprojects/packagecache/"
tar -xJf "$M/src/subprojects/packagecache/wayland-protocols-1.50.tar.xz" -C "$M/src/subprojects"
```

## Image (cold only; afterwards reuse by tag)

```bash
docker build -t powervr-lab:trixie tools/powervr-lab
docker image inspect powervr-lab:trixie --format '{{.Id}}' | tee "$M/image-digest.txt"
docker run --rm powervr-lab:trixie dpkg-query -W > "$M/dpkg-inventory.txt"
```

Alternatively, for the recorded set use the local `env-lock/` from
[RESULTS.md](RESULTS.md). Check the archive digest there, then restore
the original build image with `zstd -dc mesa-build-image.tar.zst | docker load`
from that directory. That original image compiled both Mesa builds; it
did not yet include the target `libstdc++6` used by the private probe
runtime. To replay the packaging step without a package mirror, use a
fresh build context containing only the saved `.deb`:

```bash
ctx=$(mktemp -d)
cp "$ENV_LOCK/libstdc++6_14.2.0-19_arm64.deb" "$ctx/"
printf '%s\n' 'FROM powervr-lab:trixie' \
    'COPY libstdc++6_14.2.0-19_arm64.deb /tmp/libstdc++.deb' \
    'RUN dpkg -i /tmp/libstdc++.deb' > "$ctx/Dockerfile"
docker build --network=none -t powervr-lab:offline-runtime "$ctx"
export PVR_LAB_IMAGE=powervr-lab:offline-runtime
```

`aarch64.ini`, `build-mesa.sh`, `vktest.c`, `shader.comp`, `LICENSE.vktest`
live in this directory (`$T=tools/powervr-lab`, mounted read-only as
`/tools`). One work root `$M/work` is bound as `/work` for every step.

## Replay (warmed/offline path)

```bash
T=tools/powervr-lab
export M   # as above

# 1. native build: 4 tool binaries + ICD + shim (shim is test-only, never staged)
JOBS=3 "$T/build-mesa.sh" "$M/src" "$M/work" bash -lc '
 set -eux
 meson setup /work/native /src --buildtype=release -Dvulkan-drivers=imagination \
   -Dgallium-drivers= -Dplatforms= -Degl=disabled -Dgbm=disabled -Dglx=disabled \
   -Dopengl=false -Dgles1=disabled -Dgles2=disabled -Dllvm=enabled \
   -Dmesa-clc=enabled -Dprecomp-compiler=enabled -Dbuild-tests=false -Dtools=drm-shim
 ninja -C /work/native -j"$JOBS" src/compiler/clc/mesa_clc \
   src/compiler/spirv/vtn_bindgen2 src/imagination/pco/uscgen/pco_clc \
   src/imagination/pdsc/pdsc_precomp \
   src/imagination/vulkan/libvulkan_powervr_mesa.so \
   src/imagination/drm-shim/libpowervr_noop_drm_shim.so
 mkdir -p /work/native-bin /work/smoke
 for t in mesa_clc vtn_bindgen2 pco_clc pdsc_precomp; do
   f=$(find /work/native/src -name "$t" -type f | head -1)
   install -m755 "$f" /work/native-bin/"$t"; done'

# 2. private ICD manifest (real file inside the work mount)
"$T/build-mesa.sh" "$M/src" "$M/work" bash -lc 'mkdir -p /work
 printf %s "{\"file_format_version\":\"1.0.0\",\"ICD\":{\"api_version\":\"1.2.0\",\"library_path\":\"/work/native/src/imagination/vulkan/libvulkan_powervr_mesa.so\"}}" > /work/icd.json
 cat /work/icd.json'

# 3. synthetic enumeration — no submission, shim fakes BVNC .183
"$T/build-mesa.sh" "$M/src" "$M/work" bash -lc '
 timeout 60 env VK_DRIVER_FILES=/work/icd.json \
   LD_PRELOAD=/work/native/src/imagination/drm-shim/libpowervr_noop_drm_shim.so \
   PVR_SHIM_DEVICE_BVNC=36.56.104.183 PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 \
   vulkaninfo --summary'      # expect deviceID 0x36104183, open-source Mesa driver

# 4. arm64 target (uses /work/native-bin for mesa-clc/precomp=system)
JOBS=3 "$T/build-mesa.sh" "$M/src" "$M/work" bash -lc '
 set -eux; export PATH=/work/native-bin:$PATH
 meson setup /work/arm64 /src --cross-file /tools/aarch64.ini \
   --prefix=/opt/a733-pvr --libdir=lib --buildtype=release \
   -Dvulkan-drivers=imagination -Dimagination-srv=false -Dgallium-drivers=zink \
   -Dplatforms=wayland -Degl=enabled -Dgbm=enabled -Dglx=disabled \
   -Dglvnd=disabled -Dllvm=disabled -Dmesa-clc=system \
   -Dprecomp-compiler=system -Dgallium-va=disabled -Dbuild-tests=false
 ninja -C /work/arm64 -j"$JOBS"
 DESTDIR=/work/stage meson install -C /work/arm64 --no-rebuild --strip'

# 5. smoke build + gated tests (each timeout 30; expected failures asserted)
"$T/build-mesa.sh" "$M/src" "$M/work" bash -lc '
 set -eux
 cc -std=c11 -D_XOPEN_SOURCE=700 -Wall -Wextra -Werror -O2 /tools/vktest.c -lvulkan -o /work/smoke/pvr-smoke
 aarch64-linux-gnu-gcc -std=c11 -D_XOPEN_SOURCE=700 -Wall -Wextra -Werror -O2 /tools/vktest.c -lvulkan -o /work/smoke/pvr-smoke.arm64
 glslangValidator -V /tools/shader.comp -o /work/smoke/shader.comp.spv && spirv-val /work/smoke/shader.comp.spv
 SHIM=/work/native/src/imagination/drm-shim/libpowervr_noop_drm_shim.so ICD=/work/icd.json
 timeout 30 env VK_DRIVER_FILES=$ICD LD_PRELOAD=$SHIM PVR_SHIM_ENHANCEMENTS=35421 \
   PVR_SHIM_DEVICE_BVNC=36.56.104.183 PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 \
   /work/smoke/pvr-smoke --pipeline-only /work/smoke/shader.comp.spv
 if timeout 30 env VK_DRIVER_FILES=$ICD LD_PRELOAD=$SHIM PVR_SHIM_ENHANCEMENTS=35421 \
   PVR_SHIM_DEVICE_BVNC=36.56.104.183 PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 \
   /work/smoke/pvr-smoke --hardware-compute /work/smoke/shader.comp.spv; then exit 1; else rc=$?; test "$rc" = 1; fi
 if timeout 30 env VK_DRIVER_FILES=$ICD LD_PRELOAD=$SHIM PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 \
   /work/smoke/pvr-smoke --pipeline-only /work/smoke/shader.comp.spv; then exit 1; else rc=$?; test "$rc" = 1; fi'

# 6. stage smoke + private headless runtime (arm64; local lab bundle only)
"$T/build-mesa.sh" "$M/src" "$M/work" bash -lc '
 set -eux
 L=/work/stage/opt/a733-pvr/share/a733-lab
 install -D -m755 /work/smoke/pvr-smoke.arm64 "$L/pvr-smoke"
 install -D -m644 /work/smoke/shader.comp.spv /tools/vktest.c /tools/shader.comp /tools/LICENSE.vktest "$L/"
 PR=/work/stage/opt/a733-pvr/probe-runtime; mkdir -p "$PR"
 # Ask the target interpreter for its transitive closure (not host ldd).
 for f in /work/smoke/pvr-smoke.arm64 /work/stage/opt/a733-pvr/lib/libvulkan_powervr_mesa.so; do
   qemu-aarch64 /lib/ld-linux-aarch64.so.1 --list "$f" > /tmp/ld-list
   while read -r soname arrow path rest; do
     if [[ $arrow == "=>" && $path == /* ]]; then cp -L "$path" "$PR/$soname"; fi
   done < /tmp/ld-list
 done
 cp -L /lib/ld-linux-aarch64.so.1 "$PR/"
 dpkg-query -W > /work/stage/opt/a733-pvr/probe-runtime/dpkg-inventory.txt
 # launch (board, headless compute only):
 #   /opt/a733-pvr/probe-runtime/ld-linux-aarch64.so.1 --inhibit-cache \
 #     --library-path /opt/a733-pvr/probe-runtime:/opt/a733-pvr/lib \
 #     /opt/a733-pvr/share/a733-lab/pvr-smoke --hardware-compute \
 #     /opt/a733-pvr/share/a733-lab/shader.comp.spv
 #   env: VK_DRIVER_FILES=<icd.json with library_path=/opt/a733-pvr/lib/libvulkan_powervr_mesa.so>'
```

Kernel side (summary; see `patches/wip/powervr-a733-7.2.9.patch`): config
delta over `kernels/a733-v7.2.9/.config` is
`CONFIG_DRM=m CONFIG_DRM_POWERVR=m CONFIG_LOCALVERSION="-a733-pvr-trial"
CONFIG_LOCALVERSION_AUTO=n`; build `Image modules
allwinner/sun60i-a733-orangepi-4-pro.dtb
allwinner/sun60i-a733-orangepi-4-pro-pvr-lab.dtb` with
`ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-` on scratch `cand-src` @
`a476c017e705`. OTA-view: copy `include/config/kernel.release`, `.config`,
`modules.order/.builtin/.builtin.modinfo`, `arch/arm64/boot/Image`, the lab
DTB renamed under `arch/arm64/boot/dts/allwinner/sun60i-a733-orangepi-4-pro.dtb`,
and the two `aic8800` .ko into a scratch `ota-view`, then
`scripts/check-a733-build.py "$VIEW"`. No autoload, promotion or hardware
claims — payload staging for GPU tree/firmware/ICD is a separate step after
bench verification.

## Rebuild and seal the kernel set

From the project root, with `PORT` set to the porting workspace and `M` a
new scratch directory as above. Do not point `O` at the integration build.
`CONFIG_IN` is either the sealed trial `boot/config`, or the saved control
input `baseline.config` (SHA-256 `c88462e8d79bfa01b127cb6e7de8c0540d2226e9296134c867bc51d5271fd158`).

```bash
set -eu
T=tools/powervr-lab
BASE=a476c017e70526441daf34f4446f6803d77286a8
K=$M/kernel
O=$M/kout
git clone --local --no-checkout "$PORT/kernels/a733-v7.2.9" "$K"
git -C "$K" switch --detach "$BASE"
git -C "$K" apply --check "$(realpath patches/wip/powervr-a733-7.2.9.patch)"
git -C "$K" apply "$(realpath patches/wip/powervr-a733-7.2.9.patch)"
mkdir -p "$O"
cp "$CONFIG_IN" "$O/.config"
"$K/scripts/config" --file "$O/.config" -m DRM -m DRM_POWERVR \
    --set-str LOCALVERSION -a733-pvr-trial -d LOCALVERSION_AUTO
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-
export KBUILD_BUILD_USER=offline KBUILD_BUILD_HOST=a733 KBUILD_BUILD_VERSION=2
export KBUILD_BUILD_TIMESTAMP='Tue Nov 24 00:00:00 UTC 2026'
make -C "$K" O="$O" olddefconfig
make -C "$K" O="$O" -j3 Image modules allwinner/sun60i-a733-orangepi-4-pro.dtb \
    allwinner/sun60i-a733-orangepi-4-pro-pvr-lab.dtb
make -C "$K" O="$O" INSTALL_MOD_PATH="$M/kmodules" modules_install
depmod -b "$M/kmodules" "$(cat "$O/include/config/kernel.release")"
"$T/seal-lab.sh" "$O" "$M/kmodules" "$M/work/stage" "$FW_DIR" "$M/first-seal"
```

`FW_DIR` is the verified firmware snapshot containing `LICENSE.powervr`
and `powervr/rogue_36.56.104.183_v1.fw`, **not** vendor `/lib/firmware`.
The sealer refuses an existing destination and an enabled GPU DTB, checks
the Image/config/full vermagic and module load plan, makes a private
`ota-view`, then extracts and verifies the new archive. The archive hash
identifies those precise bytes; a rebuild with newer Debian packages or a
different kernel toolchain must receive a **new** manifest. The original
kernel build used GCC 16.2.0 and binutils 2.47; the Mesa target build used
Debian GCC 14.2.0. No rebuild inherits a board result.

See the [consumer trace and bench gates](../../docs/archive/2026-11-24-powervr-offline.md)
before preparing an actual board trial.
