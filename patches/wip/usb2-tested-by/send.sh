#!/usr/bin/env bash
# Send the test report for the A733 USB 2.0 series, as a reply to patch 5. Run by the owner.
# usage: send.sh test   to your own address only
#        send.sh        to the author, the maintainers and the lists
#        send.sh dry    show what would be sent; nothing is sent
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
me="alex092lap@gmail.com"
mode=${1:-send}
case $mode in send|test|dry) ;; *) echo "usage: send.sh [test|dry]" >&2; exit 2 ;; esac

mail=$(mktemp -d)/reply.eml
{
	echo "From: Alexander Grec <$me>"
	echo "Subject: Re: [PATCH v4 5/8] arm64: dts: allwinner: sun60i-a733-orangepi-4-pro: Enable USB 2.0 host"
	echo
	cat "$here/reply.txt"
} > "$mail"

if [ "$mode" = test ]; then
	to=(--to="$me")
else
	to=(--to=alastair@d-silva.org --to=wens@kernel.org --to=jernej.skrabec@gmail.com
	    --to=samuel@sholland.org --to=gregkh@linuxfoundation.org --to=stern@rowland.harvard.edu
	    --to=robh@kernel.org --to=krzk+dt@kernel.org --to=conor+dt@kernel.org
	    --cc=vinicius.eduardo.pedrosa@gmail.com --cc=paulojjj@gmail.com --cc=arnd@arndb.de
	    --cc=linux-sunxi@lists.linux.dev --cc=linux-usb@vger.kernel.org
	    --cc=devicetree@vger.kernel.org --cc=linux-arm-kernel@lists.infradead.org
	    --cc=linux-kernel@vger.kernel.org)
fi
extra=(--confirm=always)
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
	--in-reply-to="20261220223254.3478569-6-alastair@d-silva.org" \
	"${to[@]}" "${extra[@]}" "$mail"
