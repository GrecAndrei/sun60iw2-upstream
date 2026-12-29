#!/usr/bin/env bash
# Send the RAM and start-up report for Alastair D'Silva's A733 U-Boot series. Run by the owner.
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
	echo "Subject: Re: [PATCH 19/26] sunxi: dram: a733: Add Allwinner A733 LPDDR5 DRAM driver"
	echo
	cat "$here/reply.txt"
} > "$mail"

if [ "$mode" = test ]; then
	to=(--to="$me")
else
	to=(--to=alastair@d-silva.org
	    --cc=trini@konsulko.com
	    --cc=andre.przywara@arm.com
	    --cc=daniel@makrotopia.org
	    --cc=peng.fan@nxp.com
	    --cc=neil.armstrong@linaro.org
	    --cc=dlan@gentoo.org
	    --cc=dlan@kernel.org
	    --cc=enzo.adriano.code@gmail.com
	    --cc=junhui.liu@pigmoral.tech
	    --cc=hdegoede@redhat.com
	    --cc=ilias.apalodimas@linaro.org
	    --cc=jh80.chung@samsung.com
	    --cc=lukma@nabladev.com
	    --cc=tanmay.kathpalia@altera.com
	    --cc=linux-sunxi@lists.linux.dev
	    --cc=u-boot@lists.u-boot-project.org)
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
	--in-reply-to='20261113023236.569054-20-alastair@d-silva.org' \
	"${to[@]}" "${extra[@]}" "$mail"
