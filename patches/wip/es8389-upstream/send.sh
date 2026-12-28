#!/usr/bin/env bash
# Sign off and send the ES8389 series. Run by the owner, in a terminal.
# usage: send.sh test   to your own address only
#        send.sh        to the maintainers and lists
#        send.sh dry    show what would be sent; no sign-off, nothing sent
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
kernel=${KERNEL:-$(realpath "$here/../../../../../artifacts/worktrees/a733-pcie")}
branch=wip/es8389-upstream
base=asoc/for-next
me="alex092lap@gmail.com"
mode=${1:-send}

case $mode in send|test|dry) ;; *) echo "usage: send.sh [test|dry]" >&2; exit 2 ;; esac
[ "$(git -C "$kernel" config user.email)" = "$me" ] || { echo "git user.email is not $me" >&2; exit 1; }

sign=()
if [ "$mode" != dry ]; then
	if ! perl -MIO::Socket::SSL -MAuthen::SASL -e1 2>/dev/null; then
		echo "git send-email needs two Perl modules."
		sudo pacman -S --needed perl-io-socket-ssl perl-authen-sasl
	fi
	echo "Adding Signed-off-by: $(git -C "$kernel" config user.name) <$me> certifies the"
	echo "Developer Certificate of Origin, https://developercertificate.org/ ."
	read -r -p "Have you read the patches, and do you certify them? Type yes: " answer
	[ "$answer" = yes ] || exit 1
	sign=(--signoff)
fi

out=$(mktemp -d)
git -C "$kernel" format-patch -q -v3 "${sign[@]}" --cover-letter --cover-from-description=subject \
	--description-file="$here/description.txt" --base="$(git -C "$kernel" rev-parse "$base")" \
	-o "$out" "$base..$branch"

# The session link is of no use to anyone else
sed -i '/^Claude-Session:/d' "$out"/*.patch

if [ "$mode" = test ]; then
	to=(--to="$me" --suppress-cc=all)
else
	to=(--to=broonie@kernel.org --to=zhangyi@everest-semi.com
	    --cc=lgirdwood@gmail.com --cc=perex@perex.cz --cc=tiwai@suse.com
	    --cc=linux-sound@vger.kernel.org --cc=linux-kernel@vger.kernel.org)
	# do not copy the addresses in the Co-Authored-By lines
	to+=(--suppress-cc=misc-by)
fi
extra=(--confirm=always)
[ "$mode" = dry ] && extra=(--dry-run --confirm=never)

secrets=~/.config/secrets/gmail.env
if [ -z "${GMAIL_APP_PASSWORD:-}" ] && [ -r "$secrets" ]; then
	. "$secrets"
fi

# With GMAIL_APP_PASSWORD set, git reads the password from the environment, so
# it never shows up in the process list. Otherwise git asks for it.
auth=()
if [ -n "${GMAIL_APP_PASSWORD:-}" ]; then
	auth=(-c credential.helper=
	      -c 'credential.helper=!f() { [ "$1" != get ] || echo "password=$GMAIL_APP_PASSWORD"; }; f')
fi

git -C "$kernel" "${auth[@]}" send-email --smtp-server=smtp.gmail.com --smtp-server-port=587 \
	--smtp-encryption=tls --smtp-user="$me" --from="$(git -C "$kernel" config user.name) <$me>" \
	--thread --no-chain-reply-to "${to[@]}" "${extra[@]}" "$out"/*.patch
echo "The files that were used are in $out"
