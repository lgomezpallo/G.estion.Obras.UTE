# Workflows de Oracle (desactivados)

Estos workflows operaban un despliegue de G.O. en una VM de Oracle. **No son el
despliegue de la aplicación en uso.**

- La app que se usa hoy está publicada en Freebuff Sites:
  `https://gestion-de-obras-fx28wd.freebuff.site/` (proyecto de Sites
  "Gestión de Obras", entorno `production`).
- El código y la publicación de esa app viven en la conversación que creó ese
  proyecto de Sites, no en este repositorio.
- La VM de Oracle no tiene G.O. instalado: el 07/12/2026 se comprobó que no
  existe el directorio del proyecto, ni el servicio `go-ute`, ni el dominio
  `go-ute.duckdns.org` en DNS.

## Por qué están acá y no en `.github/workflows/`

GitHub Actions solo ejecuta los archivos `.yml` que están en
`.github/workflows/`. Al moverlos aquí quedan como referencia histórica, sin
correrse ni consumir minutos de Actions, y siguen en el historial de Git.

## Si alguna vez se retoman

```
git mv legado/oracle/workflows/<archivo>.yml .github/workflows/
```

Después, revisar los secretos del entorno `go-ute-oracle` y leer
[`docs/OPERACION_ORACLE.md`](../../docs/OPERACION_ORACLE.md). Hace falta, además,
crear el subdominio `go-ute.duckdns.org` y completar el alta de passkey por SSH.
