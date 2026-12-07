# La app de Gestión de Obras en Oracle

Estado: **07/12/2026**. La app deja de depender de Freebuff Sites. A partir de
acá el código vive en este repositorio, los datos viven en Google Drive y el
proceso corre en la VM de Oracle.

## Dónde queda cada cosa

| Pieza | Dónde | Quién la administra |
| --- | --- | --- |
| Código (pantalla, servidor, pruebas) | este repositorio, carpeta `app/` | GitHub |
| Datos de la app (obras, partes, personal) | Drive, carpeta «Gestión de Obras», archivo `base-gestion-obras.json` | tu cuenta de Google |
| Adjuntos (PDF, fotos) | Drive, misma carpeta | tu cuenta de Google |
| Copia de respaldo de la base y de los adjuntos | `/var/lib/gestion-obras` en la VM | systemd, sólo si Drive no responde |
| Proceso, HTTPS, dominio | VM de Oracle (`gestion-obras.service` + Caddy) | los workflows de este repositorio |

La app no necesita que Freebuff esté abierto ni que este chat exista: el
servidor escucha en la VM y Caddy le pone HTTPS con renovación automática.

## Qué corre en la VM

- `/opt/gestion-obras/` código instalado (sólo lectura, dueño `root`).
- `/var/lib/gestion-obras/` datos locales: usuarios con PIN, base de respaldo,
  adjuntos que no pudieron subirse a Drive.
- `/etc/gestion-obras/app.env` configuración (`0640`, root:obras).
- Servicio `gestion-obras.service`, usuario de sistema `obras`, escucha en
  `127.0.0.1:8030` (nunca expuesto directo: sólo Caddy lo publica).
- Un bloque entre `# === GESTION DE OBRAS (app) ===` y `# === FIN GESTION DE
  OBRAS ===` dentro de `/etc/caddy/Caddyfile`. Cada despliegue reemplaza sólo
  ese bloque; el resto del Caddyfile no se toca y queda un `.bak-gestion-obras`.

## Desplegar una versión nueva

1. Cambiar lo que haga falta en `app/` y hacer commit en `main`.
2. El workflow **Desplegar la app en Oracle** corre solo (o a mano desde
   Actions → Run workflow).
3. Revisa el resumen: ahí aparece `APP_URL=https://…`.

El workflow usa los mismos secretos que el resto de la operación de Oracle
(entorno `go-ute-oracle`): `ORACLE_HOST`, `ORACLE_USER`, `ORACLE_SSH_KEY`.

## Dominio y HTTPS

- Si existe la variable de repositorio `APP_DOMINIO`, se publica con ese
  dominio (Settings → Secrets and variables → Actions → Variables).
- Si no existe, se arma uno con la IP pública y `sslip.io`
  (`obras-<ip-con-guiones>.sslip.io`): sirve para arrancar hoy, sin comprar ni
  delegar nada.
- Para pasar a un dominio propio: apuntar el DNS a la IP de la VM, cargar
  `APP_DOMINIO` y volver a correr el workflow. Caddy pide el certificado solo.

## Google Drive

Para que la base y los adjuntos vivan en Drive hacen falta credenciales OAuth
del servidor, una sola vez:

1. En Google Cloud, proyecto propio → APIs y servicios → habilitar **Google
   Drive API** → Credenciales → Crear ID de cliente OAuth de tipo **Aplicación
   web**.
2. En «URIs de redireccionamiento autorizados» pegar exactamente:
   `https://<dominio>/api/drive/callback` (la app también lo muestra en
   Configuración → Google Drive, con el botón «Copiar la dirección de retorno»).
3. Guardar `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` como secretos del
   entorno `go-ute-oracle` en este repositorio y volver a correr el workflow:
   quedan en `/etc/gestion-obras/app.env` sin pasar por el chat.
4. Abrir la app → Configuración → Google Drive → **Conectar con Google** y
   autorizar con la cuenta dueña de los datos.

Mientras Drive no esté conectado la app funciona igual, con la base en el disco
de la VM. Al conectar Drive, la copia local sube y desde ahí la que manda es la
de Drive.

## Pasar los datos que hoy están en el sitio de Freebuff

1. En el sitio actual (`https://gestion-de-obras-fx28wd.freebuff.site/`) entrar
   y abrir Configuración → Google Drive → **Conectar con Google**, y después
   **Probar**. Eso deja `base-gestion-obras.json` en la carpeta «Gestión de
   Obras» de esa cuenta.
2. En la app de la VM, conectar Drive con **la misma cuenta de Google**. Al
   abrir, la app toma ese archivo: no hay que volver a cargar nada.
3. Los adjuntos subidos desde el sitio quedan con su enlace de Drive, así que
   siguen funcionando.

Si el sitio actual no tuviera credenciales de Google configuradas, ese paso va
a avisar «Faltan las credenciales de Google»: en ese caso los datos no se pueden
exportar solos desde el sitio y hay que volver a cargarlos en la app de la VM.

## Usuarios

- La primera vez, la app pide crear el usuario administrador (nombre + PIN de
  4 a 8 números). El PIN se guarda con `scrypt`, nunca en texto plano.
- El administrador da de alta al resto y puede cambiar PIN o dar de baja.
- La sesión es una cookie firmada con HMAC (`HttpOnly`, `SameSite=Lax`,
  `Secure`), válida 180 días; se cierra desde Configuración → Salir.

## Verificación y diagnóstico

```bash
# en la VM
systemctl status gestion-obras --no-pager
journalctl -u gestion-obras -n 50 --no-pager
curl -sS http://127.0.0.1:8030/health
curl -sS -o /dev/null -w '%{http_code}\n' https://<dominio>/
```

`/health` responde si el servidor está arriba, cuántos usuarios tiene y si Drive
está conectado. No expone datos de obras ni credenciales.

## Probar el servidor sin la VM

```bash
python3 -m pytest -q tests/test_app_servidor.py
GO_DATOS=/tmp/go-datos GO_HOST=127.0.0.1 GO_PUERTO=8030 python3 app/servidor.py
```
