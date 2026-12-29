#!/usr/bin/env bash
# Mesa with the open PowerVR driver for this GPU, cross-built against the image's libraries.
# usage: build-mesa.sh SYSROOT     (build-rootfs.sh calls this)
. "$(dirname "$0")/common.sh"
need meson ninja aarch64-linux-gnu-g++ pkg-config glslangValidator llvm-config wayland-scanner
S=$(realpath "${1:?sysroot}")
M=$WORK/mesa
# a finished build of the same source and patch is used again
STAMP="$MESA_URL $(sha256sum "$HERE/mesa-26.3.2-a733.patch" | cut -d' ' -f1)"
if [ "$(cat "$OUT/mesa/.a733-stamp" 2>/dev/null)" = "$STAMP" ]; then
	say "Mesa: already built"
	exit 0
fi
fetch "$MESA_URL" "$WORK/dl/mesa.tar.xz"
if [ ! -e "$M/.a733-done" ]; then
	rm -rf "$M" && mkdir -p "$M/src"
	tar -xf "$WORK/dl/mesa.tar.xz" -C "$M/src" --strip-components=1
	patch -d "$M/src" -p1 -s < "$HERE/mesa-26.3.2-a733.patch"
	touch "$M/.a733-done"
fi
# tools that run on this computer during the cross build
if [ ! -x "$M/tools/pdsc_precomp" ]; then
	meson setup "$M/host" "$M/src" -Dbuildtype=release -Dmesa-clc=enabled -Dprecomp-compiler=enabled \
		-Dtools= -Dgallium-drivers= -Dvulkan-drivers=imagination -Dplatforms= -Dglx=disabled \
		-Degl=disabled -Dgbm=disabled -Dopengl=false -Dgles1=disabled -Dgles2=disabled -Dllvm=enabled -Dvideo-codecs=
	ninja -C "$M/host" -j"$JOBS" src/compiler/clc/mesa_clc src/compiler/spirv/vtn_bindgen2 \
		src/imagination/pco/uscgen/pco_clc src/imagination/pdsc/pdsc_precomp
	mkdir -p "$M/tools"
	find "$M/host" -type f -perm -u+x \( -name mesa_clc -o -name vtn_bindgen2 -o -name pco_clc -o -name pdsc_precomp \) \
		-exec cp {} "$M/tools/" \;
fi
export PATH=$M/tools:$PATH
cat > "$M/cross.ini" <<C
[binaries]
c = ['aarch64-linux-gnu-gcc', '--sysroot=$S']
cpp = ['aarch64-linux-gnu-g++', '--sysroot=$S']
ar = 'aarch64-linux-gnu-gcc-ar'
strip = 'aarch64-linux-gnu-strip'
pkg-config = 'pkg-config'
[properties]
sys_root = '$S'
pkg_config_libdir = '$S/usr/lib/pkgconfig:$S/usr/share/pkgconfig'
needs_exe_wrapper = true
[built-in options]
c_args = ['-mcpu=cortex-a55']
cpp_args = ['-mcpu=cortex-a55']
c_link_args = ['-B$S/usr/lib', '-L$S/usr/lib', '-Wl,-rpath-link,$S/usr/lib']
cpp_link_args = ['-B$S/usr/lib', '-L$S/usr/lib', '-Wl,-rpath-link,$S/usr/lib']
[host_machine]
system = 'linux'
cpu_family = 'aarch64'
cpu = 'aarch64'
endian = 'little'
C
rm -rf "$M/arm" "$OUT/mesa"
meson setup "$M/arm" "$M/src" --cross-file "$M/cross.ini" --prefix=/opt/mesa-a733 -Dlibdir=lib -Dbuildtype=release \
	-Dmesa-clc=system -Dprecomp-compiler=system -Dgallium-drivers=zink -Dvulkan-drivers=imagination \
	-Dplatforms=wayland -Dgbm=enabled -Dglvnd=disabled -Dglx=disabled -Degl=enabled -Dgles2=enabled \
	-Dllvm=disabled -Dvideo-codecs= -Dvalgrind=disabled -Dbuild-tests=false -Dgallium-rusticl=false
ninja -C "$M/arm" -j"$JOBS"
DESTDIR="$OUT/mesa" meson install -C "$M/arm" --no-rebuild >/dev/null
echo "$STAMP" >"$OUT/mesa/.a733-stamp"
