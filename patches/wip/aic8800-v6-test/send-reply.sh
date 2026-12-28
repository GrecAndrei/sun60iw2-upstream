#!/usr/bin/env bash
# Send the test report for the AIC8800D80 Wi-Fi driver v6. Run by the owner.
# usage: send-reply.sh test   to your own address only
#        send-reply.sh        to the authors, the maintainer and the lists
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
	echo "Subject: Re: [PATCH wireless-next v6 3/3] wifi: aic: Add the AIC8800D80 and D80N FullMAC driver"
	echo
	cat "$here/reply.txt"
} > "$mail"

if [ "$mode" = test ]; then
	to=(--to="$me")
else
	to=(--to=yanli.yang@bedmex.com --to=zhirunliu@aicsemi.com
	    --cc=johannes@sipsolutions.net --cc=dijiaxu@aicsemi.com
	    --cc=chunqiuliu@aicsemi.com --cc=zilinwang@aicsemi.com
	    --cc=cindywang@aicsemi.com --cc=liheng.wei@bedmex.com
	    --cc=linux-wireless@vger.kernel.org --cc=linux-kernel@vger.kernel.org)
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
	--in-reply-to='fb5b4d91ba3d889743631c34e1a3bb9a75c2bc51.1797474519.git.yanli.yang@bedmex.com' \
	"${to[@]}" "${extra[@]}" "$mail"
