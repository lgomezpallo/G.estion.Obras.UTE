# Acceso de G.O.: Google + passkeys (decisión 27/10/2026)

## Requisito definitivo
- Inicio de sesión con cuenta Google (OIDC).
- Tras primer inicio correcto, el usuario podrá registrar una passkey (WebAuthn) para ingresar en Chrome/Android con desbloqueo biométrico o PIN/patrón del dispositivo.
- El sistema **no** almacena huellas ni imágenes biométricas.
- Cuentas, sesiones y passkeys pertenecen exclusivamente a Gestión de Obras UTE; IAchat y Router no comparten identidad.
- No publicar una clave compartida como contraseña de producción.

## Autenticación de Google
- Registrar una app web OIDC en Google Cloud, con origen HTTPS real de G.O., Client ID y URI(s) de redirección correctas.
- Backend verifica tokens de identidad: firma, audiencia (GO_GOOGLE_CLIENT_ID), emisor y expiración.
- Identificar usuarios mediante el claim estable `sub`, NO correo como identificador principal.
- Mantener lista de cuentas autorizadas; nunca admitir por defecto cualquier cuenta Google.
- Emitir una sesión HTTP-only, Secure, SameSite con identidad de usuario y revocación del lado servidor.
- Proteger login y mutaciones contra CSRF, fijación de sesión, repetición y abuso.

## Passkeys
- WebAuthn requiere HTTPS y dominio de G.O. (RP ID). Por eso la configuración real viene después de definir el subdominio.
- Enrolamiento únicamente después de una sesión de Google autenticada.
- Verificar challenge de uso único, origin, RP ID, flags UV/UP, firma y contador cuando proceda.
- Almacenar sólo public key, credential ID, sign count, flags y usuario; nunca biometría.
- Permitir revocar una passkey y mantener acceso de recuperación con Google.

## Implicancias para el esquema
La base operativa de obras conserva pocas tablas estables. Autenticación agrega estructuras pequeñas de seguridad (usuarios, sesiones, credenciales passkey, desafíos transitorios) que no crecen por obra ni por mes.

## Estado
Diseño especificado, **implementación e integración pendientes**. No afirmar que Google/passkeys están activos en Oracle hasta comprobar con Chrome en teléfono real.

Referencias:
- https://developers.google.com/identity/openid-connect/openid-connect
- https://developers.google.com/identity/gsi/web/guides/verify-google-id-token
- https://developers.google.com/identity/passkeys/developer-guides
