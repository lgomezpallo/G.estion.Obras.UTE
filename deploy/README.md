# Preparación del servicio G.O. en Oracle

El archivo `deploy/go-ute.service` es **una plantilla**, todavía no está habilitado en Oracle.

## Separación de servicios

- G.O. usa exclusivamente el puerto local 127.0.0.1:8020.
- `WorkingDirectory` apunta sólo a `/opt/go-ute`; no importar módulos de otros proyectos.
- La BD PostgreSQL `go_ute` y el rol `go_ute_app` ya existen.
- El archivo actual `/etc/go-ute/db.env` es root-only; **el usuario go-ute no puede leerlo**. No cambiar permisos indiscriminadamente.

## Preparación pendiente en el servidor

1. Crear usuario de sistema `go-ute`, directorios `/opt/go-ute` y `/var/lib/go-ute` con permisos propios.
2. Copiar el código versionado a `/opt/go-ute` y construir el entorno virtual sin depender de rutas de otros servicios.
3. Preparar `/etc/go-ute/app.env` con dueño root y grupo `go-ute`, modo 0640, copiando en el servidor únicamente la variable necesaria de conexión; evitar imprimir secretos en CI/logs.
4. Configurar `GO_PASSWORD_HASH`, `GO_SESSION_SECRET`, `GO_PUBLIC_ORIGIN`, `GO_ROUTER_URL` y `GO_ROUTER_TOKEN` exclusivamente en ese archivo. El token Router debe estar autorizado para G.O.
5. Ejecutar pruebas de integración de PostgreSQL, Router y autenticación, y luego arrancar el servicio local.
6. Comprobar `/health` local y `/api/readiness` con sesión autenticada. `/health` por sí solo **no prueba** que PostgreSQL ni Router respondan.
7. Configurar Caddy en hostname dedicado y HTTPS; recién entonces comprobar instalación PWA en Chrome.

## Limitaciones actuales

No hay historial de conversaciones persistente del lado del servidor, ni protecciones suficientes contra intentos repetidos de acceso. El manifiesto usa ícono SVG, que no garantiza todos los requisitos de instalabilidad entre dispositivos; conviene agregar PNG 192/512. Falta prueba conversacional real con Router y extremo a extremo.
