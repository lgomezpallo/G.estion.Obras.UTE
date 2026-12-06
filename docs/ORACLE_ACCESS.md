# Conectar GitHub Actions de G.O. a Oracle

Todos los workflows de operación viven en **este** repositorio y usan un entorno
de GitHub propio: `go-ute-oracle`. No se reutiliza ni se importa el entorno de
otro proyecto.

## Configuración única

En **Settings → Environments → New environment**, crear `go-ute-oracle` y añadir
en **Environment secrets**:

| Secreto | Contenido |
| --- | --- |
| `ORACLE_HOST` | IP pública o DNS de la VM de G.O. |
| `ORACLE_USER` | Usuario SSH de despliegue (`ubuntu` en imágenes Ubuntu, `opc` en Oracle Linux). |
| `ORACLE_SSH_KEY` | Clave privada completa, con sus líneas `BEGIN`/`END`, autorizada en `~/.ssh/authorized_keys` de ese usuario. |

Opcional, en **Environment variables**:

| Variable | Para qué sirve |
| --- | --- |
| `ORACLE_HOST_KEY_FINGERPRINT` | Fija otra huella Ed25519 del servidor si la VM se reinstala. Por defecto se usa la huella conocida de la instancia actual. |
| `GO_ORACLE_ENVIRONMENT` | Cambia el nombre del entorno que aparece en los mensajes de error. |

Los valores nunca se pegan en el chat del proyecto, en issues, en logs ni en
archivos versionados. Cargalos directamente en GitHub.

## Comprobación

**Actions → Comprobar Oracle para G.O. → Run workflow** ejecuta
`scripts/diagnose_oracle.sh`, que valida la huella del servidor, autentica y
hace lecturas (`systemctl is-active`, presencia de `python3`/`psql`). No
modifica nada.

Un resultado verde demuestra conectividad, no que G.O. esté desplegado ni que
PostgreSQL y Router respondan para G.O.

## Si falla

`scripts/oracle_ssh_preflight.sh` termina con un código distinto por causa y
nombra el secreto faltante:

| Código | Significado |
| --- | --- |
| 2 | Falta `ORACLE_HOST`, `ORACLE_USER` o `ORACLE_SSH_KEY` en `go-ute-oracle`. |
| 3 | `ORACLE_SSH_KEY` no es una clave privada OpenSSH usable (truncada, con passphrase o en formato PEM). |
| 4 | El host no responde en el puerto 22. |
| 5 | La huella del servidor no coincide con la fijada. |
| 6 | La clave no está autorizada para ese usuario. |

Para obtener la clave pública derivada del secreto (nunca la privada) y
autorizarla en el servidor:

```bash
ORACLE_SSH_KEY='...' bash scripts/oracle_ssh_preflight.sh --print-public-key
```
