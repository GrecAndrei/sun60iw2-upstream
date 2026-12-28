#!/usr/bin/env bash
# Send the answer to Vinicius Pedrosa about the A733 CPU clocks. Run by the owner.
# usage: send-reply.sh test   to your own address only
#        send-reply.sh        to Vinicius Pedrosa, Andre Przywara and linux-sunxi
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
	echo "Subject: Re: A733 CPU CCU: one clock per CPU domain?"
	echo
	cat "$here/reply.txt"
} > "$mail"

if [ "$mode" = test ]; then
	to=(--to="$me")
else
	to=(--to=vinicius.eduardo.pedrosa@gmail.com --cc=andre.przywara@arm.com
	    --cc=linux-sunxi@lists.linux.dev)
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
	--in-reply-to='20261205145853.1650883-1-vinicius.eduardo.pedrosa@gmail.com' \
	"${to[@]}" "${extra[@]}" "$mail"
