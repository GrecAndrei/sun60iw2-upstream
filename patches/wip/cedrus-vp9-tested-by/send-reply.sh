#!/usr/bin/env bash
# Send the test report for the Cedrus VP9 series by Jernej Skrabec. Run by the owner.
# usage: send-reply.sh test   to your own address only
#        send-reply.sh        to the author, the maintainers and the lists
#        send-reply.sh now    the same without asking, for a shell without a terminal
#        send-reply.sh dry    show what would be sent; nothing is sent
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
me="alex092lap@gmail.com"
mode=${1:-send}
case $mode in send|now|test|dry) ;; *) echo "usage: send-reply.sh [now|test|dry]" >&2; exit 2 ;; esac

mail=$(mktemp -d)/reply.eml
{
	echo "From: Alexander Grec <$me>"
	echo "Subject: Re: [PATCH 0/3] staging: media: cedrus: add VP9 decoding for H616"
	echo
	cat "$here/reply.txt"
} > "$mail"

if [ "$mode" = test ]; then
	to=(--to="$me")
else
	to=(--to=jernej.skrabec@gmail.com
	    --cc=mchehab@kernel.org --cc=hverkuil@kernel.org --cc=mripard@kernel.org
	    --cc=paulk@sys-base.io --cc=gregkh@linuxfoundation.org --cc=wens@kernel.org
	    --cc=samuel@sholland.org --cc=nicolas.dufresne@collabora.com
	    --cc=linux-media@vger.kernel.org --cc=linux-staging@lists.linux.dev
	    --cc=linux-arm-kernel@lists.infradead.org --cc=linux-sunxi@lists.linux.dev
	    --cc=linux-kernel@vger.kernel.org)
fi
extra=(--confirm=always)
[ "$mode" = now ] && extra=(--confirm=never)
[ "$mode" = dry ] && extra=(--dry-run --confirm=never)

secrets=~/.config/secrets/gmail.env
if [ -z "${GMAIL_APP_PASSWORD:-}" ] && [ -r "$secrets" ]; then
	. "$secrets"
fi
# git reads the password from the environment, so it never shows up in the process list
auth=()
if [ -n "${GMAIL_APP_PASSWORD:-}" ]; then
	auth=(-c credential.helper=
	      -c 'credential.helper=!f() { [ "$1" != get ] || echo "password=$GMAIL_APP_PASSWORD"; }; f')
	export GMAIL_APP_PASSWORD
fi

git "${auth[@]}" send-email --smtp-server=smtp.gmail.com --smtp-server-port=587 \
	--smtp-encryption=tls --smtp-user="$me" --from="Alexander Grec <$me>" \
	--suppress-cc=all --no-thread --no-signed-off-by-cc \
	--in-reply-to='20261127065523.3685726-1-jernej.skrabec@gmail.com' \
	"${to[@]}" "${extra[@]}" "$mail"
