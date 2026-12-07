# Operación de G.O. en Oracle

> **Estado (07/12/2026): estos workflows están desactivados.** La app que se
> usa hoy está publicada en Freebuff Sites
> (`https://gestion-de-obras-fx28wd.freebuff.site/`), no en Oracle. Los
> workflows `go-ute-*.yml` y `oracle-go-check.yml` se movieron a
> [`legado/oracle/workflows/`](../legado/oracle/workflows/) para que GitHub no
> los ejecute; se conservan como referencia. La VM de Oracle no tiene G.O.
> instalado y no es el despliegue de la app.


G.O. se opera desde este repositorio. Los workflows de `.github/workflows/`
hablan con Oracle usando el entorno `go-ute-oracle` (ver
[ORACLE_ACCESS.md](ORACLE_ACCESS.md)) y la huella fijada del servidor.

## Workflows

| Workflow | Qué hace | Modifica el servidor |
| --- | --- | --- |
| `oracle-go-check.yml` | Comprueba SSH y lee estados de servicios. | No |
| `go-ute-oracle-inventory.yml` | Inventario de servicios, puertos, disco y directorio de G.O. | No |
| `go-ute-postgresql-check.yml` | Diagnóstico de paquetes, clusters y puerto 5432. | No |
| `go-ute-caddy-inspect.yml` | Lee Caddy enmascarando destinos y directivas sensibles. | No |
| `go-ute-check-repo-access.yml` | Verifica la deploy key de G.O. contra GitHub desde Oracle. | No |
| `go-ute-stage.yml` | Clona/actualiza G.O. en Oracle y corre las pruebas. | Solo el clon y `.venv` |
| `go-ute-bootstrap-oracle.yml` | Crea la clave de lectura `~/.ssh/go_ute_repo_readonly`. | Crea la clave |
| `go-ute-install-postgres.yml` | Instala PostgreSQL y crea la base/rol `go_ute`. | Sí, una sola vez |
| `go-ute-db-schema.yml` | Aplica `migrations/001_initial.sql` y verifica con rollback. | Sí |
| `go-ute-private-service.yml` | Instala el servicio systemd en `127.0.0.1:8020`. | Sí |
| `go-ute-enable-https.yml` | Agrega el host de G.O. a Caddy con rollback. | Sí |
| `go-ute-router-authorize.yml` | Crea el token exclusivo de G.O. en Router. | Sí, en `/etc/go-ute/app.env` |
| `go-ute-router-chat-check.yml` | Comprueba el contrato G.O. → Router sin inferencia. | No |
| `go-ute-check-private-integration.yml` | Verifica servicio, permisos, PostgreSQL y rechazo sin sesión. | Ajusta permisos de `/etc/go-ute` |
| `go-ute-passkeys-deploy.yml` | Despliegue: migraciones, pruebas, publicación y smoke público. | Sí |

## Orden de una instalación nueva

1. `oracle-go-check` (acceso).
2. `go-ute-oracle-inventory` (qué hay en la VM).
3. `go-ute-bootstrap-oracle` → copiar la clave **pública** a
   **Settings → Deploy keys** de este repositorio, sin permiso de escritura.
4. `go-ute-check-repo-access`.
5. `go-ute-install-postgres` → `go-ute-db-schema`.
6. `go-ute-stage`.
7. `go-ute-private-service`.
8. `go-ute-router-authorize` → `go-ute-router-chat-check`.
9. `go-ute-enable-https`.
10. Alta inicial de passkey desde una terminal SSH privada de Oracle
    (ver README, sección de alta inicial).
11. `go-ute-check-private-integration` y `go-ute-passkeys-deploy`.

## Despliegue manual

`go-ute-passkeys-deploy.yml` corre solo por `workflow_dispatch`, a mano, sin
cron. Se lo ejecuta cuando hay cambios para publicar. En cada corrida actualiza
el clon de Oracle con
`git pull --ff-only origin main`, compara la revisión con
`/var/lib/go-ute/deployed-revision` y, si cambió, instala dependencias, corre
las pruebas, aplica migraciones, reinicia el servicio y revierte el código si el
health check o el smoke de WebAuthn fallan.

La activación inicial de passkey es una compuerta: sin una passkey registrada o
un código de alta vigente, el script termina con código 75 y **no** toca el
servicio.

## Corte desde la operación anterior

Hasta ahora el despliegue de G.O. lo ejecutaban workflows alojados en el
repositorio de IAchat. Al activar este repositorio hay que apagar los del otro
lado para no tener dos desplegadores sobre el mismo servicio:

1. Confirmar que `go-ute-oracle` tiene los tres secretos y que
   `Comprobar Oracle para G.O.` da verde.
2. Ejecutar una vez `G.O. desplegar acceso con huella` a mano y confirmar que
   termina en verde.
3. En el repositorio de IAchat, deshabilitar todos los workflows
   `.github/workflows/go-ute-*.yml` (Actions → workflow → `···` → *Disable
   workflow*).
4. Recién entonces usar `G.O. desplegar acceso con huella` como único
desplegador. Aquí no hay `schedule`: cada despliegue se lanza a mano.

Los workflows del repositorio de IAchat sí corren por cron; mientras sigan
activos, sus corridas y un despliegue manual de este repositorio pueden pisarse
sobre el mismo `/opt/go-ute`, porque el `concurrency` de cada repositorio no los
coordina entre sí.

## Router

Router sigue siendo el único servicio compartido, tal como fija el contrato del
README: G.O. no importa código de IAchat ni comparte su base ni sus usuarios,
pero la inferencia pasa por Router con un token propio de G.O. Para dejar de
depender también de Router haría falta un cambio de arquitectura aparte
(proveedor propio o Router propio); este repositorio no lo asume.
