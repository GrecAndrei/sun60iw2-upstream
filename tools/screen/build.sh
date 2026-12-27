#!/bin/sh
# Build the screen sharing programs into the folder given (default: ./out).
# SYSROOT must hold the board's Wayland headers and libraries.
set -e
out=$(realpath -m "${1:-out}")
S=${SYSROOT:?set it to the folder with the board libraries}
cd "$(dirname "$0")"
mkdir -p "$out"
for p in wlr-screencopy-unstable-v1 linux-dmabuf-v1; do
	wayland-scanner client-header $p.xml "$out/$p.h"
	wayland-scanner private-code $p.xml "$out/$p.c"
done
aarch64-linux-gnu-gcc -O2 -Wall -idirafter "$S/usr/include" -I"$out" \
	-o "$out/a733-cast" a733-cast.c "$out"/*-v1.c \
	-L"$S/usr/lib" -Wl,-rpath-link,"$S/usr/lib" -Wl,--allow-shlib-undefined \
	-lwayland-client
cc -O2 -Wall -o "$out/a733-window" a733-window.c -lSDL3 -lavcodec -lavutil
