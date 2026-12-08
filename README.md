# Gestión de Obras UTE (G.O.)

Aplicación **independiente** para seguimiento conversacional de obras pluviales.

## Contrato de independencia
- Código, configuración, usuarios, PWA, base PostgreSQL, documentos, servicio y **despliegue** propios: este repositorio contiene sus propios workflows de operación y su propio entorno de secretos de GitHub (`go-ute-oracle`).
- El **Router principal** es el único servicio que G.O. comparte con IAchat, con token propio de G.O.
- No copiar claves, conversaciones, base SQLite ni endpoints administrativos de IAchat.
- No habilitar proveedores pagos ni fallback comercial; política de gratuidad falla cerrada.
- Ningún workflow de este repositorio exige que IAchat esté activo ni modifica sus servicios.

## Independencia de operación (06/12/2026)

- Los workflows de despliegue y administración de G.O. (`go-ute-*.yml`) se movieron a este repositorio. Ya no se opera G.O. desde el repositorio de IAchat.
- Los secretos de Oracle son propios de este repositorio, en el entorno `go-ute-oracle`. Ver [docs/ORACLE_ACCESS.md](docs/ORACLE_ACCESS.md).
- Las comprobaciones de "IAchat activo" se retiraron de los workflows: que IAchat esté caído ya no bloquea una migración, una instalación ni un despliegue de G.O.
- Guía de operación y orden de ejecución: [docs/OPERACION_ORACLE.md](docs/OPERACION_ORACLE.md).
- **Estado (07/12/2026):** hasta hoy la app en uso se servía desde Freebuff Sites (`https://gestion-de-obras-fx28wd.freebuff.site/`). Los workflows de la instalación Python quedaron desactivados en [`legado/oracle/`](legado/oracle/).
- **App propia (07/12/2026):** la app —el mismo frontend que se usa hoy más su servidor— vive en [`app/`](app/) y se publica en la VM de Oracle con [`desplegar-app-oracle.yml`](.github/workflows/desplegar-app-oracle.yml). Código en este repositorio, datos en la propia VM (Google Drive es una copia opcional) y respaldo descargable en `/respaldo`; no depende de Freebuff para seguir funcionando. Ver [docs/APP_EN_ORACLE.md](docs/APP_EN_ORACLE.md).

## Objetivo de primera instalación
PWA accesible por HTTPS desde Chrome, chat con contexto, registro consultable en PostgreSQL y confirmación explícita de documentos y asociaciones ambiguas.

## Estado comprobado (26/10/2026)
- Repositorio privado creado.
- El diagnóstico GitHub Actions de IAchat confirmó conectividad SSH hacia Oracle, IAchat y Router activos.
- Existe un paquete local de prototipo de G.O., **aún no publicado aquí**.
- G.O. aún **no está instalado** ni tiene URL pública verificada.
- El acceso SSH se configuró originalmente con los secretos del repositorio de IAchat; desde el 06/12/2026 G.O. usa su propio entorno `go-ute-oracle` en este repositorio (ver [docs/ORACLE_ACCESS.md](docs/ORACLE_ACCESS.md)).

## Próximos hitos
1. Importar y versionar prototipo y pruebas de G.O. en este repositorio.
2. Probar chat, PostgreSQL, Router y autenticación con datos aislados.
3. Configurar secretos de despliegue de G.O. sin divulgar ni reutilizar contraseñas de IAchat.
4. Desplegar servicio propio en Oracle (puerto interno previsto 8020), configurar HTTPS, comprobar health y la instalación de la PWA.
5. Entregar enlace de Chrome solamente tras verificación.

**Regla de datos:** el chat es el canal cotidiano; los documentos se analizan y sus incorporaciones requieren confirmación del usuario. Distinguir previsto, realizado y pendiente; preservar histórico y fuentes.

## Seguridad
No subir Excel con datos laborales, imágenes, certificados, contraseñas, tokens, claves privadas, ni archivos .env al repositorio, aunque sea privado.
## Avance del 26/10 — integración sin despliegue

En `go_ute/` se incorporaron interfaz inicial, endpoints de conversación, cliente de Router, registro de propuestas, confirmación transaccional y consultas sobre PostgreSQL. Los cambios están versionados, **no validados contra servicios reales**.

```bash
python -m pip install -r requirements-chat.txt
python -m pytest -q
python -m go_ute.preflight
python -m uvicorn go_ute.app:app --host 127.0.0.1 --port 8020
```

`preflight` sólo verifica variables de entorno. La comprobación real de tablas en modo lectura está en `go_ute.db_health.inspect_database()`.

**No publicar aún:** la web usa una clave de sesión temporal y no tiene usuarios/sesiones definitivas; el manifiesto PWA todavía carece de íconos; no hay migración formal versionada, y GitHub Actions de este repositorio no tiene credenciales SSH Oracle comprobadas. No se ha entregado una URL pública.


## Estado de entrega — 28/10/2026

- **Código:** WebAuthn/passkeys implementado con verificación criptográfica, challenge de 5 minutos, protección contra reutilización, cookies HttpOnly/Secure y alta inicial de un solo uso. Se corrigió el error de variable indefinida que impedía completar el login.
- **Pruebas CI:** [ejecución 40671769723](https://github.com/lgomezpallo/G.estion.Obras.UTE/actions/runs/40671769723) aprobada con **41 pruebas** (1 advertencia de dependencias). Las pruebas de WebAuthn usan dobles de prueba; no equivalen a una autenticación biométrica real desde Android.
- **Router grande:** deshabilitado por defecto. Sólo se invoca cuando `GO_ROUTER_ENABLED=1` y se han validado previamente contrato, credenciales y política de gratuidad. Las pruebas de Router son simuladas.
- **Despliegue:** el workflow `G.O. desplegar acceso con huella` de este repositorio se ejecuta a mano, prueba el código y aplica la migración de autenticación (ver [docs/OPERACION_ORACLE.md](docs/OPERACION_ORACLE.md)). No cambia el servicio público mientras no haya una passkey registrada o un código inicial vigente creado desde Oracle. No se generan ni publican códigos en GitHub Actions.
- **Pendiente para acceso real:** completar alta inicial por terminal privada de Oracle, verificar logs de despliegue y probar en Chrome/Android. No considerar publicada ni lista una PWA por aprobar CI.

### Alta inicial segura (una sola vez)

Primero, confirmar que el workflow aplicó `migrations/002_passkeys.sql` en Oracle. En una **terminal SSH interactiva y privada**, ejecutar:

```bash
sudo bash -c 'set -a; . /etc/go-ute/app.env; set +a; cd /home/ubuntu/Proyecto/Aplicaciones/GestionObrasUTE; /opt/go-ute/.venv/bin/python scripts/bootstrap_passkey.py'
```

El código se muestra **únicamente en esa terminal** y vence a las 24 horas. Nunca enviarlo por chat, email ni GitHub. Si el código se pierde, ejecutar el mismo comando agregando `--rotate` al script. Luego, el despliegue automático puede habilitar el registro desde el botón **Primer ingreso**. El servidor almacena sólo el hash del código y lo invalida al completar el registro. No usar este procedimiento para recuperar una passkey ya registrada; requiere un mecanismo administrativo separado.
