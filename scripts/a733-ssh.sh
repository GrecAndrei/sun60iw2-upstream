#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Open an SSH session to the A733, locating its current DHCP lease first.

set -euo pipefail

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
USER=${A733_USER:-root}
PORT=${A733_PORT:-22}
IDENTITY_FILE=${A733_IDENTITY_FILE:-"$HOME/.ssh/id_ed25519_a733"}
KNOWN_HOSTS=${A733_KNOWN_HOSTS:-"$PROJECT_DIR/../../artifacts/config/a733-known-hosts"}
HOST_KEY_ALIAS=${A733_HOST_KEY_ALIAS:-a733-board}

[[ -f $IDENTITY_FILE ]] || {
	echo "A733 SSH identity not found: $IDENTITY_FILE" >&2
	echo "Set A733_IDENTITY_FILE to the board's private key." >&2
	exit 1
}
[[ -f $KNOWN_HOSTS ]] || {
	echo "pinned A733 host key file not found: $KNOWN_HOSTS" >&2
	echo "Set A733_KNOWN_HOSTS to the UART-verified known-hosts file." >&2
	exit 1
}

HOST=$("$SCRIPT_DIR/find-a733-host.sh" --port "$PORT")
echo "Connecting to A733 at $HOST" >&2
# The pinned file is the only trust anchor: StrictHostKeyChecking=yes refuses an
# unknown or changed key rather than learning it.
exec ssh -i "$IDENTITY_FILE" -o IdentitiesOnly=yes -p "$PORT" \
	-o ConnectTimeout=10 -o HostKeyAlias="$HOST_KEY_ALIAS" -o UserKnownHostsFile="$KNOWN_HOSTS" \
	-o StrictHostKeyChecking=yes "$USER@$HOST" "$@"
