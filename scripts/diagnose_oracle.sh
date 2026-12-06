#!/usr/bin/env bash
# Diagnóstico de acceso a Oracle de G.O., solo lectura.
# Usa la huella fijada y el manejo de clave de scripts/oracle_ssh_*.sh.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
bash "$here/oracle_ssh_preflight.sh" --connect
bash "$here/oracle_ssh_exec.sh" <<'REMOTE'
set -euo pipefail
printf 'Oracle: conectado\n'
for svc in go-ute router postgresql caddy; do
  printf '%s: ' "$svc"
  systemctl is-active "$svc" 2>/dev/null || true
done
command -v python3
command -v psql || true
test ! -e /etc/systemd/system/go-ute.service || echo "G.O. ya tiene servicio"
REMOTE
