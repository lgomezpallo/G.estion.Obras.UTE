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
# Dónde vive realmente el código: el despliegue lo busca en
# $HOME/Proyecto/Aplicaciones/GestionObrasUTE. Solo lectura.
printf 'usuario: %s home: %s\n' "$(id -un)" "$HOME"
for d in "$HOME/Proyecto/Aplicaciones/GestionObrasUTE" $(find "$HOME" /opt /srv -maxdepth 5 -type d -name GestionObrasUTE -print 2>/dev/null || true); do
  printf 'candidato: %s git=%s\n' "$(printf '%s' "$d" | sed "s|^$HOME|~|")" "$( [ -d "$d/.git" ] && echo si || echo no )"
done
if [ -d /opt/go-ute ]; then echo '/opt/go-ute: existe'; else echo '/opt/go-ute: no existe'; fi
if [ -e /etc/systemd/system/go-ute.service ]; then echo 'unit go-ute: existe'; else echo 'unit go-ute: no existe'; fi
printf 'revision desplegada: %s\n' "$(sudo -n cat /var/lib/go-ute/deployed-revision 2>/dev/null | head -1 || true)"
REMOTE
