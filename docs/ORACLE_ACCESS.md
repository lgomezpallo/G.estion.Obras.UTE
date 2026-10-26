# Conectar GitHub Actions de G.O. a Oracle

El flujo `.github/workflows/oracle-go-check.yml` usa el entorno de GitHub **oracle-production** del repositorio **G.estion.Obras.UTE**.

En este repositorio, entrar a **Settings → Environments → New environment**, crear `oracle-production`, y añadir en **Environment secrets**:
- `ORACLE_HOST`: IP o DNS de Oracle
- `ORACLE_USER`: usuario SSH de despliegue
- `ORACLE_SSH_KEY`: clave privada autorizada en Oracle

Los secretos de IAchat **no se comparten automáticamente** con G.O. No colocar estos valores en el chat ni en archivos versionados. Para una separación fuerte, utilizar una nueva clave SSH y un usuario de despliegue de permisos limitados en Oracle.

Después, abrir **Actions → Comprobar Oracle para G.O. → Run workflow**. El flujo sólo ejecuta lecturas y comprueba huella SSH conocida.

Un resultado verde demuestra conectividad, no que G.O. esté desplegado, ni que PostgreSQL y Router funcionen para G.O.

Faltan antes de publicar:
- correr CI y corregir cualquier fallo;
- migración inicial en PostgreSQL con rol de BD exclusivo;
- sesión segura y límites de intentos de acceso verificados;
- servicio propio y HTTPS;
- PWA instalada y prueba real extremo a extremo.
