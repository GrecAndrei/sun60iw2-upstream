#!/bin/sh
# Build the relief Vulkan app and its shaders into a NEW output directory.
set -eu

die() { echo "build.sh: $*" >&2; exit 1; }
[ $# -eq 1 ] || die "usage: build.sh NEW_OUTPUT"
OUT=$1
mkdir -- "$OUT" || die "output must be new and parent must exist: $OUT"

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
CC=${CC:-cc}
CFLAGS="-std=c11 -D_XOPEN_SOURCE=700 -Wall -Wextra -Werror -O2"

"$CC" $CFLAGS "$HERE/relief.c" -I"$HERE" -lvulkan -o "$OUT/relief"
case ${STATIC_CPU:-0} in
0) static=;;
1) static=-static;;
*) die 'STATIC_CPU must be 0 or 1';;
esac
"$CC" $CFLAGS $static "$HERE/cpu.c" -o "$OUT/relief-cpu"

glslangValidator -V --target-env vulkan1.1 -I"$HERE" "$HERE/relief.comp" -o "$OUT/direct.spv"
glslangValidator -V --target-env vulkan1.1 -I"$HERE" -DTILED=1 "$HERE/relief.comp" -o "$OUT/tiled.spv"
glslangValidator -V --target-env vulkan1.1 -I"$HERE" -DEXPORT=1 "$HERE/relief.comp" -o "$OUT/export.spv"
glslangValidator -V --target-env vulkan1.1 -I"$HERE" "$HERE/screen.vert" -o "$OUT/screen.spv"
glslangValidator -V --target-env vulkan1.1 -I"$HERE" "$HERE/color.frag" -o "$OUT/color.spv"
glslangValidator -V --target-env vulkan1.1 -I"$HERE" -DRASTER=1 "$HERE/color.frag" -o "$OUT/raster.spv"
glslangValidator -V --target-env vulkan1.1 -I"$HERE" -DRASTER=1 -DTONE_TABLE=1 "$HERE/color.frag" -o "$OUT/raster-table.spv"
glslangValidator -V --target-env vulkan1.1 -I"$HERE" -DEXPORT=1 -DTONE_TABLE=1 "$HERE/relief.comp" -o "$OUT/export-table.spv"

for f in "$OUT"/direct.spv "$OUT"/tiled.spv "$OUT"/export.spv "$OUT"/export-table.spv "$OUT"/screen.spv "$OUT"/color.spv "$OUT"/raster.spv "$OUT"/raster-table.spv; do
	spirv-val --target-env vulkan1.1 "$f"
done
python3 -B "$HERE/atlas.py" palette "$OUT/palette.rgba"
python3 -B "$HERE/tones.py" "$OUT/tones.rgba"
echo "built: $OUT"
