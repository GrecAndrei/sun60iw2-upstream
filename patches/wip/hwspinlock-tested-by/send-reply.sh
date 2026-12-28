#!/usr/bin/env bash
# Send the test report for the sun6i hwspinlock fix by Nguyen Minh Tien. Run by the owner.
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
	echo "Subject: Re: [PATCH 1/3] hwspinlock: sun6i: Get the clock and the reset without names"
	echo
	cat "$here/reply.txt"
} > "$mail"

if [ "$mode" = test ]; then
	to=(--to="$me")
else
	to=(--to=tien.nguyenminh@embeddedlinux.blog
	    --cc=wilken.gottwalt@posteo.net
	    --cc=andersson@kernel.org
	    --cc=baolin.wang@linux.alibaba.com
	    --cc=robh@kernel.org
	    --cc=krzk+dt@kernel.org
	    --cc=conor+dt@kernel.org
	    --cc=wens@kernel.org
	    --cc=jernej.skrabec@gmail.com
	    --cc=samuel@sholland.org
	    --cc=pjw@kernel.org
	    --cc=palmer@dabbelt.com
	    --cc=aou@eecs.berkeley.edu
	    --cc=alex@ghiti.fr
	    --cc=p.zabel@pengutronix.de
	    --cc=andre.przywara@arm.com
	    --cc=bage@debian.org
	    --cc=linux-remoteproc@vger.kernel.org
	    --cc=devicetree@vger.kernel.org
	    --cc=linux-arm-kernel@lists.infradead.org
	    --cc=linux-sunxi@lists.linux.dev
	    --cc=linux-riscv@lists.infradead.org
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
	--in-reply-to='20260927025626.69614-2-tien.nguyenminh@embeddedlinux.blog' \
	"${to[@]}" "${extra[@]}" "$mail"
