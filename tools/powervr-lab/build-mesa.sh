#!/usr/bin/env bash
# build-mesa.sh SRC WORK [cmd ...]
#
# Run cmd inside the powervr-lab Debian trixie image as the invoking
# unprivileged uid. Only three paths are mounted:
#   SRC  -> /src    (read-only; the pinned Mesa tree)
#   WORK -> /work   (read-write; all build output lands here)
#   TOOLS-> /tools  (read-only; this directory, for aarch64.ini)
# With no cmd, opens an interactive bash. JOBS is passed through (default 1).
set -eu

die() { echo "build-mesa.sh: $*" >&2; exit 1; }
[ $# -ge 2 ] || die "usage: build-mesa.sh SRC WORK [cmd ...]"

SRC=$(realpath -e "$1") || die "SRC does not exist: $1"
WORK=$(realpath -m "$2")
shift 2

# Refuse to treat the source tree (or a path inside or containing it) as
# the output dir.
case "$WORK" in
	"$SRC"|"$SRC"/*) die "refusing source tree as output: $WORK" ;;
esac
case "$WORK" in
	/) die "refusing filesystem root as output" ;;
esac
case "$SRC" in
	"$WORK"/*) die "refusing ancestor of source as output: $WORK" ;;
esac
mkdir -p "$WORK"

TOOLS=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
IMAGE=${PVR_LAB_IMAGE:-powervr-lab:trixie}
JOBS=${JOBS:-1}
[ $# -gt 0 ] || set -- bash

exec docker run --rm -i --network none \
	--user "$(id -u):$(id -g)" \
	-v "$SRC:/src:ro" \
	-v "$WORK:/work" \
	-v "$TOOLS:/tools:ro" \
	-e JOBS -e HOME=/work \
	-w /work \
	"$IMAGE" "$@"
