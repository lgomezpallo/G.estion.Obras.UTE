#!/usr/bin/env bash
# Despliega la app propia de Gestión de Obras en la VM de Oracle.
#
# Uso (lo llama .github/workflows/desplegar-app-oracle.yml):
#   bash scripts/desplegar_app_oracle.sh ruta/al/paquete.tar.gz
#
# Reutiliza los mismos secretos del entorno `go-ute-oracle` que el resto de los
# workflows: ORACLE_HOST, ORACLE_USER y ORACLE_SSH_KEY. La huella del servidor
# se fija igual que en scripts/oracle_ssh_exec.sh.
#
# Variables opcionales:
#   APP_DOMINIO          dominio con el que se publica (ej. obras.midominio.com).
#                        Vacío: se deriva de la IP pública con sslip.io.
#   GOOGLE_CLIENT_ID     cliente OAuth de Google (para Drive). Vacío: se conserva
#   GOOGLE_CLIENT_SECRET el que ya esté configurado en la VM.
#
# Las credenciales de Google sólo llegan a la VM cuando corre este despliegue:
# después de cargar o cambiar esos secretos hay que volver a ejecutarlo.
#
# Nunca imprime la clave privada ni el secreto de Google.
set -uo pipefail
set +x

PAQUETE="${1:-}"
HOST="${ORACLE_HOST:-}"
USER_NAME="${ORACLE_USER:-}"
SSH_KEY="${ORACLE_SSH_KEY:-}"
EXPECTED_FINGERPRINT="${ORACLE_HOST_KEY_FINGERPRINT:-SHA256:UDVMx6HCL8d412N+TaY4O0Ob1rGVTWI6vKmz0Dm3yyY}"
DOMINIO="${APP_DOMINIO:-}"
CLIENTE_ID="${GOOGLE_CLIENT_ID:-}"
CLIENTE_SECRETO="${GOOGLE_CLIENT_SECRET:-}"
SERVICIO="gestion-obras"
PUERTO="8030"

fallar() { echo "::error::$*" >&2; exit 1; }

[ -n "$PAQUETE" ] && [ -f "$PAQUETE" ] || fallar "No encuentro el paquete a desplegar: '$PAQUETE'."
[ -n "$HOST" ] && [ -n "$USER_NAME" ] && [ -n "$SSH_KEY" ] || fallar "Faltan ORACLE_HOST, ORACLE_USER o ORACLE_SSH_KEY (entorno go-ute-oracle)."

trabajo="$(mktemp -d)"; chmod 700 "$trabajo"
clave="$trabajo/id_oracle"; conocidos="$trabajo/known_hosts"; entorno="$trabajo/app.env"
trap 'rm -rf "$trabajo"' EXIT

printf '%s\n' "$SSH_KEY" > "$clave"; chmod 600 "$clave"
ssh-keyscan -T 10 -t ed25519 "$HOST" 2>/dev/null > "$conocidos" || fallar "SSH no respondió en $HOST:22."
[ -s "$conocidos" ] || fallar "SSH no respondió en $HOST:22."
actual="$(ssh-keygen -lf "$conocidos" -E sha256 | awk '{print $2}' | head -1)"
[ "$actual" = "$EXPECTED_FINGERPRINT" ] || fallar "La huella de $HOST es $actual y se esperaba $EXPECTED_FINGERPRINT. No se tocó nada."
chmod 600 "$conocidos"

remoto() { # remoto < script por stdin
  ssh -i "$clave" -o IdentitiesOnly=yes -o BatchMode=yes -o PasswordAuthentication=no \
      -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$conocidos" \
      -o ConnectTimeout=15 -o ConnectionAttempts=1 "$USER_NAME@$HOST" 'bash -se'
}

copiar() {
  scp -q -i "$clave" -o IdentitiesOnly=yes -o BatchMode=yes -o PasswordAuthentication=no \
      -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$conocidos" \
      "$1" "$USER_NAME@$HOST:$2"
}

# --- 1. Dominio: el pedido o uno derivado de la IP pública -------------------
if [ -z "$DOMINIO" ]; then
  DOMINIO="$(remoto <<'REMOTE'
set -uo pipefail
ip="$(curl -fsS --max-time 10 https://api.ipify.org || curl -fsS --max-time 10 https://ifconfig.me || true)"
ip="${ip//[[:space:]]/}"
[ -n "$ip" ] || { echo "ERROR_SIN_IP"; exit 1; }
echo "obras-${ip//./-}.sslip.io"
REMOTE
)" || fallar "No pude averiguar la IP pública de la VM."
fi
DOMINIO="${DOMINIO//[[:space:]]/}"
case "$DOMINIO" in
  ""|*[!a-zA-Z0-9.-]*) fallar "APP_DOMINIO tiene caracteres inválidos: '$DOMINIO'." ;;
esac
echo "Dominio de la app: $DOMINIO"

# --- 2. Archivo de entorno ---------------------------------------------------
{
  echo "GO_HOST=127.0.0.1"
  echo "GO_PUERTO=$PUERTO"
  echo "GO_DATOS=/var/lib/gestion-obras"
  echo "GO_ORIGEN_PUBLICO=https://$DOMINIO"
  [ -n "$CLIENTE_ID" ] && echo "GOOGLE_CLIENT_ID=$CLIENTE_ID"
  [ -n "$CLIENTE_SECRETO" ] && echo "GOOGLE_CLIENT_SECRET=$CLIENTE_SECRETO"
} > "$entorno"
chmod 600 "$entorno"

# --- 3. Copiar paquete y entorno --------------------------------------------
copiar "$PAQUETE" "/tmp/gestion-obras-app.tgz" || fallar "No pude copiar el paquete a la VM."
copiar "$entorno" "/tmp/gestion-obras-app.env" || fallar "No pude copiar la configuración a la VM."

# --- 4. Instalar y publicar --------------------------------------------------
remoto <<REMOTE
set -euo pipefail
DOMINIO='$DOMINIO'
SERVICIO='$SERVICIO'
PUERTO='$PUERTO'
sudo_cmd() { sudo -n "\$@"; }
sudo_cmd true || { echo "ERROR: el usuario $USER_NAME no tiene sudo sin contraseña."; exit 1; }

echo "== usuario y carpetas =="
id obras >/dev/null 2>&1 || sudo_cmd useradd --system --home-dir /var/lib/gestion-obras --shell /usr/sbin/nologin obras
sudo_cmd install -d -m 755 /opt/gestion-obras
sudo_cmd install -d -m 755 /etc/gestion-obras
sudo_cmd install -d -o obras -g obras -m 750 /var/lib/gestion-obras

echo "== código =="
rm -rf /tmp/go-app && mkdir -p /tmp/go-app
tar -xzf /tmp/gestion-obras-app.tgz -C /tmp/go-app
sudo_cmd find /opt/gestion-obras -mindepth 1 -maxdepth 1 -exec rm -rf {} +
sudo_cmd cp -a /tmp/go-app/. /opt/gestion-obras/
sudo_cmd chown -R root:root /opt/gestion-obras
sudo_cmd chmod -R a-w /opt/gestion-obras
test -f /opt/gestion-obras/servidor.py || { echo "ERROR: falta servidor.py en el paquete."; exit 1; }
test -f /opt/gestion-obras/public/index.html || { echo "ERROR: falta public/index.html en el paquete."; exit 1; }

echo "== configuración =="
if ! grep -q '^GOOGLE_CLIENT_ID=' /tmp/gestion-obras-app.env; then
  if sudo_cmd test -f /etc/gestion-obras/app.env; then
    sudo_cmd sh -c "grep -E '^GOOGLE_(CLIENT_ID|CLIENT_SECRET)=' /etc/gestion-obras/app.env >> /tmp/gestion-obras-app.env || true"
    echo "Se conservan las credenciales de Google que ya estaban en la VM."
  fi
fi
sudo_cmd install -m 0640 -o root -g obras /tmp/gestion-obras-app.env /etc/gestion-obras/app.env
sudo_cmd install -m 0644 /opt/gestion-obras/deploy/gestion-obras.service /etc/systemd/system/gestion-obras.service
sudo_cmd systemctl daemon-reload
sudo_cmd systemctl enable "\$SERVICIO" >/dev/null
sudo_cmd systemctl restart "\$SERVICIO"
sleep 2
sudo_cmd systemctl is-active --quiet "\$SERVICIO" || { echo "ERROR: el servicio no arrancó."; sudo_cmd journalctl -u "\$SERVICIO" -n 40 --no-pager; exit 1; }

echo "== salud local =="
for intento in \$(seq 1 10); do
  if curl -fsS --max-time 3 "http://127.0.0.1:\$PUERTO/health" >/tmp/go-health.json 2>/dev/null; then break; fi
  sleep 1
done
curl -fsS --max-time 3 "http://127.0.0.1:\$PUERTO/health" >/tmp/go-health.json || { echo "ERROR: /health no responde en el puerto \$PUERTO."; sudo_cmd journalctl -u "\$SERVICIO" -n 40 --no-pager; exit 1; }
cat /tmp/go-health.json; echo

echo "== Caddy =="
CADDYFILE=/etc/caddy/Caddyfile
sudo_cmd cp -a "\$CADDYFILE" "\$CADDYFILE.bak-gestion-obras"
sudo_cmd env DOMINIO_APP="\$DOMINIO" PUERTO_APP="\$PUERTO" CADDYFILE="\$CADDYFILE" python3 - <<'PY'
import os, pathlib
ruta = pathlib.Path(os.environ["CADDYFILE"])
inicio = "# === GESTION DE OBRAS (app) ==="
fin = "# === FIN GESTION DE OBRAS ==="
texto = ruta.read_text(encoding="utf-8") if ruta.exists() else ""
partes, dentro = [], False
for linea in texto.splitlines():
    if linea.strip() == inicio:
        dentro = True
        continue
    if linea.strip() == fin:
        dentro = False
        continue
    if not dentro:
        partes.append(linea)
base = "\n".join(partes).rstrip() + "\n"
bloque = (
    "\n" + inicio + "\n"
    + os.environ["DOMINIO_APP"] + " {\n"
    + "\tencode zstd gzip\n"
    + "\treverse_proxy 127.0.0.1:" + os.environ["PUERTO_APP"] + "\n"
    + "}\n" + fin + "\n"
)
ruta.write_text(base + bloque, encoding="utf-8")
print("bloque de Caddy actualizado para " + os.environ["DOMINIO_APP"])
PY
sudo_cmd caddy validate --config "\$CADDYFILE" --adapter caddyfile >/tmp/caddy-validate.log 2>&1 || {
  echo "ERROR: el Caddyfile quedó inválido; se restaura el anterior."
  sudo_cmd cp -a "\$CADDYFILE.bak-gestion-obras" "\$CADDYFILE"
  tail -20 /tmp/caddy-validate.log
  exit 1
}
sudo_cmd systemctl reload caddy
echo "Caddy recargado."

echo "== HTTPS público =="
ok=0
for intento in \$(seq 1 20); do
  if curl -fsS --max-time 5 "https://\$DOMINIO/health" >/tmp/go-health-publico.json 2>/dev/null; then
    cat /tmp/go-health-publico.json; echo; ok=1; break
  fi
  sleep 3
done
if [ "\$ok" != "1" ]; then
  echo "AVISO: https://\$DOMINIO todavía no responde (el certificado puede tardar unos minutos). La app quedó arriba en 127.0.0.1:\$PUERTO."
  echo "== diagnóstico de Caddy =="
  sudo_cmd systemctl is-active caddy || true
  sudo_cmd caddy version || true
  sudo_cmd journalctl -u caddy -n 60 --no-pager || true
  for carpeta in /var/lib/caddy/.local/share/caddy /var/lib/caddy /root/.local/share/caddy; do
    if sudo_cmd test -d "\$carpeta"; then echo "-- \$carpeta"; sudo_cmd ls -la "\$carpeta" || true; fi
  done
fi
rm -f /tmp/gestion-obras-app.tgz /tmp/gestion-obras-app.env
echo "APP_URL=https://\$DOMINIO"
REMOTE

echo "APP_URL=https://$DOMINIO" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
