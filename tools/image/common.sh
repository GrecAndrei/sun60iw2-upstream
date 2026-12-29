# Sourced by the build scripts.
# what is built gets shared: do not put the builder's name into it
export KBUILD_BUILD_USER=a733 KBUILD_BUILD_HOST=orangepi4pro
set -Eeuo pipefail
trap 'echo "error: ${BASH_SOURCE[0]##*/} line $LINENO: $BASH_COMMAND" >&2' ERR
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
WORK=$(realpath -m "${A733_WORK:-$REPO/build}")
OUT=$WORK/out
JOBS=${JOBS:-$(nproc)}
mkdir -p "$WORK/src" "$WORK/dl" "$OUT"
. "$HERE/versions.sh"

say() { printf '\n== %s\n' "$*"; }
die() { echo "error: $*" >&2; exit 1; }
need() { local c; for c in "$@"; do command -v "$c" >/dev/null || die "missing: $c (see tools/image/README.md)"; done; }
fetch() { [ -s "$2" ] || { curl -fL --retry 3 -o "$2.part" "$1" && mv "$2.part" "$2"; }; }

# patched_tree DIR URL REF PATCHDIR...: a fresh checkout of REF with the patches on top
patched_tree() {
	local dir=$1 url=$2 ref=$3 p
	shift 3
	[ -e "$dir/.a733-done" ] && return
	rm -rf "$dir"
	git init -q "$dir"
	git -C "$dir" remote add origin "$url"
	git -C "$dir" fetch -q --filter=blob:none --tags origin
	git -C "$dir" checkout -q "$ref"
	for p in "$@"; do
		git -C "$dir" -c user.name=build -c user.email=build@localhost am -q "$p"/*.patch
	done
	touch "$dir/.a733-done"
}
