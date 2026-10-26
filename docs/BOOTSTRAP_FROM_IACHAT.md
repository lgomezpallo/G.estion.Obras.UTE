# Acceso al repositorio privado desde Oracle

## Preparación comprobable

Se añadió en `lgomezpallo/I.achat.Full` el workflow independiente `.github/workflows/go-ute-bootstrap-oracle.yml` que usa únicamente su SSH ya configurado para crear en Oracle `~/.ssh/go_ute_repo_readonly` (clave privada) y mostrar **solo la clave pública**.

No publica secretos, no modifica servicios de IAchat/Router y no instala aún G.O.

## Pasos

1. Ejecutar **Preparar clave de lectura de G.O. en Oracle** desde Actions de I.achat.Full.
2. Copiar de los logs la línea que comienza `ssh-ed25519` (clave **pública**).
3. Abrir los ajustes del repositorio **G.estion.Obras.UTE → Settings → Deploy keys → Add deploy key**.
4. Pegar la clave pública, elegir un nombre descriptivo y **no marcar** `Allow write access`.
5. Recién entonces probar un `git ls-remote` desde Oracle utilizando esa clave; después planificar instalación propia de G.O.

## Limitación

El bootstrap utiliza IAchat únicamente como puente administrativo. El código y los datos de G.O. siguen independientes, y ninguna credencial privada de IAchat se copia a G.O. Para desplegar desde el repositorio de G.O. mediante GitHub Actions también haría falta configurar su propio acceso SSH, o utilizar provisionalmente el puente administrativo.
