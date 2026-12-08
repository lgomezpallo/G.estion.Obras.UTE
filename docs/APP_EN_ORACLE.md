# La app de Gestión de Obras en Oracle

Estado: **08/12/2026**. La app deja de depender de Freebuff Sites. A partir de
acá el código vive en este repositorio, los datos viven en la VM de Oracle y el
proceso corre en esa misma máquina. Google Drive es opcional: sólo guarda una
copia.

## Dónde queda cada cosa

| Pieza | Dónde | Quién la administra |
| --- | --- | --- |
| Código (pantalla, servidor, pruebas) | este repositorio, carpeta `app/` | GitHub |
| Datos de la app (obras, partes, personal) | `/var/lib/gestion-obras/base.json` en la VM | nadie más: es la fuente de verdad |
| Adjuntos (PDF, fotos) | `/var/lib/gestion-obras/archivos/` en la VM | nadie más |
| Copia de la base | Drive (opcional), carpeta «Gestión de Obras», archivo `base-gestion-obras.json` | tu cuenta de Google |
| Copia descargable | `/respaldo` en la app (JSON) | vos, cuando quieras |
| Proceso, HTTPS, dominio | VM de Oracle (`gestion-obras.service` + Caddy) | los workflows de este repositorio |

La app no necesita que Freebuff esté abierto ni que este chat exista: el
servidor escucha en la VM y Caddy le pone HTTPS con renovación automática.

## Qué corre en la VM

- `/opt/gestion-obras/` código instalado (sólo lectura, dueño `root`).
- `/var/lib/gestion-obras/` los datos: usuarios con PIN, `base.json` (la base) y
  `archivos/` (los adjuntos). Es la fuente de verdad de la app.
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

Drive es opcional. Si se conecta, la base se copia ahí en cada guardado (y los
adjuntos también), pero la app siempre lee de su disco. Para conectarlo hacen
falta credenciales OAuth del servidor, una sola vez:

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

Mientras Drive no esté conectado la app funciona igual. Al conectar Drive, si la
copia local ya tiene datos se sube a Drive; si la copia local está vacía y Drive
tiene una base, se trae una sola vez y queda guardada en la VM. Si Drive deja de
responder, la app sigue trabajando con su copia local.

## Respaldo

La app sirve una página propia de respaldo: **`https://<dominio>/respaldo`**
(pide sesión). Ahí se puede:

- **Descargar copia**: baja `gestion-obras-<fecha>.json`, un archivo con toda la
  base, que se puede guardar donde quieras.
- **Restaurar una copia**: reemplaza la base de la VM por la del archivo (sólo
  el administrador).
- **Traer de Drive**: reemplaza la base de la VM por la que esté en la carpeta
  «Gestión de Obras» de la cuenta de Google conectada (sólo el administrador).

El mismo archivo se puede bajar sin la página con `GET /api/respaldo` y subir
con `POST /api/respaldo` usando la cookie de sesión. Los adjuntos no entran en
ese JSON: viven en `/var/lib/gestion-obras/archivos/` y conviene copiarlos
aparte (por ejemplo con Drive conectado o con `scp`).

## Pasar los datos que hoy están en el sitio de Freebuff

1. En el sitio actual (`https://gestion-de-obras-fx28wd.freebuff.site/`) entrar
   y abrir Configuración → Google Drive → **Conectar con Google**, y después
   **Probar**. Eso deja `base-gestion-obras.json` en la carpeta «Gestión de
   Obras» de esa cuenta.
2. En la app de la VM, conectar Drive con **la misma cuenta de Google**
   (Configuración → Google Drive → Conectar). Después abrir
   `https://<dominio>/respaldo` y usar **Traer de Drive**: eso copia esa base a
   la VM y desde ahí los datos quedan en Oracle.
3. Los adjuntos subidos desde el sitio quedan con su enlace de Drive, así que
   siguen funcionando.

Si el sitio actual no tuviera credenciales de Google configuradas, ese paso va
a avisar «Faltan las credenciales de Google»: en ese caso los datos sólo existen
en el navegador donde se usó el sitio. Para sacarlos hay que abrir el sitio en
una computadora, entrar, abrir la consola del navegador y copiar el contenido de
`localStorage.getItem("gestion-obras:v1")` (o la clave que muestre
`Object.keys(localStorage)`) en un archivo JSON con la forma `{"db": …}`, y
después importarlo en `/respaldo`. Sin consola no hay forma de extraerlos: el
sitio no tiene botón de exportar.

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
