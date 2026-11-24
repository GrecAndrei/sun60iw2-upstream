#!/bin/sh
# Build the terrain3d viewer into a NEW output directory.
set -eu

die() { echo "build.sh: $*" >&2; exit 1; }
[ $# -eq 1 ] || die "usage: build.sh NEW_OUTPUT"
OUT=$1
mkdir -- "$OUT" || die "output must be new and parent must exist: $OUT"

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
CC=${CC:-cc}
CFLAGS="-std=c11 -D_POSIX_C_SOURCE=200809L -O2 -Wall -Wextra -Werror"

set -- "$HERE/terrain3d.c"
if [ -n "${SCENE_PREFIX:-}" ]; then
	set -- "$@" "-I$SCENE_PREFIX/include" "-L$SCENE_PREFIX/lib" \
		"-Wl,-rpath-link,$SCENE_PREFIX/lib" \
		"-Wl,-rpath-link,$SCENE_PREFIX/probe-runtime" -lEGL -lGLESv2
else
	set -- "$@" $(pkg-config --cflags egl glesv2) $(pkg-config --libs egl glesv2)
fi
case ${SCENE_SDL:-0} in
0) ;;
1)
	[ "$(uname -m)" = x86_64 ] || die "window mode requires x86_64"
	CFLAGS="$CFLAGS -DSCENE_SDL"
	set -- "$@" $(pkg-config --cflags --libs sdl2)
	;;
*) die 'SCENE_SDL must be 0 or 1';;
esac

# CFLAGS/pkg-config flags are fixed shell words; "$@" keeps paths whole.
"$CC" $CFLAGS "$@" -lm -o "$OUT/terrain3d"
echo "built: $OUT"
