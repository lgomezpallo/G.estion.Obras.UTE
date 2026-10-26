# Gestión de Obras UTE (G.O.)

Aplicación **independiente** para seguimiento conversacional de obras pluviales.

## Contrato de independencia
- Código, configuración, usuarios, PWA, base PostgreSQL, documentos y servicio propios.
- El **Router principal** es el único servicio que G.O. puede compartir con IAchat.
- No copiar claves, conversaciones, base SQLite ni endpoints administrativos de IAchat.
- No habilitar proveedores pagos ni fallback comercial; política de gratuidad falla cerrada.
- No modificar IAchat ni Router para desplegar G.O.

## Objetivo de primera instalación
PWA accesible por HTTPS desde Chrome, chat con contexto, registro consultable en PostgreSQL y confirmación explícita de documentos y asociaciones ambiguas.

## Estado comprobado (26/10/2026)
- Repositorio privado creado.
- El diagnóstico GitHub Actions de IAchat confirmó conectividad SSH hacia Oracle, IAchat y Router activos.
- Existe un paquete local de prototipo de G.O., **aún no publicado aquí**.
- G.O. aún **no está instalado** ni tiene URL pública verificada.
- El acceso SSH de IAchat utiliza secretos de su entorno **oracle-production**; no se asume que estén presentes en este repositorio.

## Próximos hitos
1. Importar y versionar prototipo y pruebas de G.O. en este repositorio.
2. Probar chat, PostgreSQL, Router y autenticación con datos aislados.
3. Configurar secretos de despliegue de G.O. sin divulgar ni reutilizar contraseñas de IAchat.
4. Desplegar servicio propio en Oracle (puerto interno previsto 8020), configurar HTTPS, comprobar health y la instalación de la PWA.
5. Entregar enlace de Chrome solamente tras verificación.

**Regla de datos:** el chat es el canal cotidiano; los documentos se analizan y sus incorporaciones requieren confirmación del usuario. Distinguir previsto, realizado y pendiente; preservar histórico y fuentes.

## Seguridad
No subir Excel con datos laborales, imágenes, certificados, contraseñas, tokens, claves privadas, ni archivos .env al repositorio, aunque sea privado.