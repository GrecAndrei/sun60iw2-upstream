#!/usr/bin/env bash
# Send the test report for Alastair D'Silva's A733 MSI-Lite power domain series. Run by the owner.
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
	echo "Subject: Re: [PATCH 4/4] arm64: dts: allwinner: sun60i-a733: Add MSI-Lite power domain nodes"
	echo
	cat "$here/reply.txt"
} > "$mail"

if [ "$mode" = test ]; then
	to=(--to="$me")
else
	to=(--to=alastair@d-silva.org
	    --cc=wens@kernel.org
	    --cc=jernej.skrabec@gmail.com
	    --cc=samuel@sholland.org
	    --cc=sboyd@kernel.org
	    --cc=ulfh@kernel.org
	    --cc=robh@kernel.org
	    --cc=krzk+dt@kernel.org
	    --cc=conor+dt@kernel.org
	    --cc=bmasney+clk@redhat.com
	    --cc=jbrunet+clk@baylibre.com
	    --cc=jbrunet@baylibre.com
	    --cc=p.zabel@pengutronix.de
	    --cc=junhui.liu@pigmoral.tech
	    --cc=andre.przywara@arm.com
	    --cc=linux-sunxi@lists.linux.dev
	    --cc=linux-clk@vger.kernel.org
	    --cc=linux-pm@vger.kernel.org
	    --cc=devicetree@vger.kernel.org
	    --cc=linux-arm-kernel@lists.infradead.org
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
	--in-reply-to='20261220222937.3460442-5-alastair@d-silva.org' \
	"${to[@]}" "${extra[@]}" "$mail"
