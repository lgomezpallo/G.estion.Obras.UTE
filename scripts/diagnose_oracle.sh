#!/usr/bin/env bash
set -euo pipefail
for key in ORACLE_HOST ORACLE_USER ORACLE_SSH_KEY; do test -n "${!key:-}" || { echo "::error::Falta $key"; exit 1; }; done
mkdir -p "$HOME/.ssh"; chmod 700 "$HOME/.ssh"
keyfile="$(mktemp "$HOME/.ssh/go-key.XXXXXX")"
knownfile="$(mktemp "$HOME/.ssh/go-known.XXXXXX")"
trap 'rm -f "$keyfile" "$knownfile"' EXIT
printf '%s\n' "$ORACLE_SSH_KEY" > "$keyfile"; chmod 600 "$keyfile"
ssh-keyscan -T 10 -t ed25519 "$ORACLE_HOST" 2>/dev/null > "$knownfile"
fingerprint="$(ssh-keygen -lf "$knownfile" -E sha256 | awk '{print $2}' | head -1)"
test "$fingerprint" = 'SHA256:JCUGOZrLtlE+FkPv+evyeSAdxDs5iYqLk7hteTpOBHI' || { echo "::error::Host SSH no coincide"; exit 1; }
ssh -i "$keyfile" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$knownfile" "$ORACLE_USER@$ORACLE_HOST" \
'printf "Oracle: conectado\n"; systemctl is-active router; systemctl is-active iachat; command -v python3; command -v psql || true; test ! -e /etc/systemd/system/go-ute.service || echo "G.O. ya tiene servicio"'
