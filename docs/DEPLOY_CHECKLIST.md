# Lista de verificación para instalar G.O. en Oracle

**No desplegar hasta cumplir las verificaciones.**

1. Código y pruebas versionados en este repositorio privado.
2. Python y dependencias reproducibles; PostgreSQL propio, sin apuntar a archivos ni base de IAchat.
3. Acceso SSH separado en el entorno GitHub de G.O. (las credenciales de otro repositorio no se heredan).
4. Usuario de servicio, directorio y archivo de entorno propios; servicio `go-ute.service` en puerto local `8020`.
5. Cuenta de BD exclusiva y migraciones reejecutables; respaldos y prueba de restauración.
6. Router vía URL interna permitida con token propio de G.O., sin alterar la instancia principal; bloquear consumo pago en Router y cuentas.
7. Autenticación con sesiones seguras y HTTPS antes de exposición externa.
8. Proxy público con dominio o subdominio dedicado, certificado TLS y rutas `/health`, `/manifest.webmanifest`, `/sw.js`.
9. Prueba real desde Chrome: instalar, iniciar sesión, conversar, proponer movimiento, confirmar, cerrar, reabrir y consultar.
10. Confirmar que IAchat/Router siguen saludables y que los datos nunca se mezclan.

No publicar como listo si sólo funcionan pruebas simuladas.
