#!/usr/bin/env bash
# Ejecuta en Oracle, por SSH, el script que recibe por stdin.
#
# Centraliza en un solo lugar el manejo de la clave privada, la fijación de la
# huella del servidor y la limpieza, para que los workflows de G.O. solo
# describan lo que hacen en la máquina remota.
#
# Uso en un workflow:
#   bash scripts/oracle_ssh_preflight.sh --connect
#   bash scripts/oracle_ssh_exec.sh <<'REMOTE'
#   set -euo pipefail
#   systemctl is-active go-ute
#   REMOTE
#
# Requiere ORACLE_HOST, ORACLE_USER y ORACLE_SSH_KEY (secretos del entorno
# `go-ute-oracle`). ORACLE_HOST_KEY_FINGERPRINT permite fijar otra huella.
#
# Códigos de salida:
#   2  faltan secretos
#   4  el host no responde en el puerto SSH
#   5  la huella del servidor no coincide con la fijada
#   7  no llegó ningún script por stdin
#   *  el código con el que terminó el `ssh` (el script remoto corre con -e)
set -uo pipefail
set +x

HOST="${ORACLE_HOST:-}"
USER_NAME="${ORACLE_USER:-}"
SSH_KEY="${ORACLE_SSH_KEY:-}"
EXPECTED_FINGERPRINT="${ORACLE_HOST_KEY_FINGERPRINT:-SHA256:UDVMx6HCL8d412N+TaY4O0Ob1rGVTWI6vKmz0Dm3yyY}"
ENVIRONMENT_NAME="${GO_ORACLE_ENVIRONMENT:-go-ute-oracle}"

if [ -z "$HOST" ] || [ -z "$USER_NAME" ] || [ -z "$SSH_KEY" ]; then
  echo "::error::Faltan secretos de Oracle en el entorno $ENVIRONMENT_NAME. Ejecutá scripts/oracle_ssh_preflight.sh --connect para el diagnóstico detallado."
  exit 2
fi

remote_script="$(cat)"
if [ -z "$remote_script" ]; then
  echo "::error::No se recibió ningún script remoto por stdin."
  exit 7
fi

workdir="$(mktemp -d)"
chmod 700 "$workdir"
keyfile="$workdir/id_oracle"
knownfile="$workdir/known_hosts"
trap 'rm -rf "$workdir"' EXIT

printf '%s\n' "$SSH_KEY" > "$keyfile"
chmod 600 "$keyfile"

if ! ssh-keyscan -T 10 -t ed25519 "$HOST" 2>/dev/null > "$knownfile" || [ ! -s "$knownfile" ]; then
  echo "::error::SSH no respondió en $HOST:22 (host, instancia o security list)."
  exit 4
fi

actual="$(ssh-keygen -lf "$knownfile" -E sha256 | awk '{print $2}' | head -1)"
if [ "$actual" != "$EXPECTED_FINGERPRINT" ]; then
  echo "::error::La huella de $HOST es $actual y la fijada es $EXPECTED_FINGERPRINT: no se autenticó ni se modificó nada."
  exit 5
fi
chmod 600 "$knownfile"

printf '%s\n' "$remote_script" | ssh -i "$keyfile" \
  -o IdentitiesOnly=yes -o BatchMode=yes -o PasswordAuthentication=no \
  -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$knownfile" \
  -o ConnectTimeout=15 -o ConnectionAttempts=1 \
  "$USER_NAME@$HOST" 'bash -se'
