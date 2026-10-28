"""Alta inicial G.O. SOLO desde terminal privada de Oracle.

Nunca ejecutar en GitHub Actions ni registrar el código en archivos/logs.
Uso: sudo -i (terminal interactiva), cargar /etc/go-ute/app.env y ejecutar
    /opt/go-ute/.venv/bin/python scripts/bootstrap_passkey.py
"""
import hashlib
import os
import secrets
import sys

def main():
    if (os.getenv("CI") or os.getenv("GITHUB_ACTIONS")
            or not sys.stdin.isatty() or not sys.stdout.isatty()):
        print("Alta bloqueada: requiere una terminal privada interactiva.", file=sys.stderr)
        return 2
    if not os.getenv("GO_DATABASE_URL"):
        print("Falta la conexión privada a PostgreSQL.", file=sys.stderr)
        return 2
    try:
        import psycopg
        with psycopg.connect(os.environ["GO_DATABASE_URL"], connect_timeout=5) as conn:
            if conn.execute("SELECT count(*) FROM go_auth_credentials").fetchone()[0]:
                print("Ya existe una passkey; no se emite otro código.")
                return 1
            row = conn.execute(
                "SELECT used_at,expires_at>now() FROM go_auth_bootstrap WHERE id=1 FOR UPDATE"
            ).fetchone()
            if row and row[0] is None and row[1] and "--rotate" not in sys.argv:
                print("Existe una activación vigente. Si se perdió, repetí con --rotate.")
                return 1
            if row and row[0] is not None:
                print("El código inicial ya se consumió. Requiere recuperación administrativa.")
                return 1
            code = secrets.token_urlsafe(32)
            digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
            conn.execute(
                """INSERT INTO go_auth_bootstrap (id,secret_hash,expires_at,used_at)
                VALUES (1,%s,now()+interval '24 hours',NULL)
                ON CONFLICT (id) DO UPDATE SET
                    secret_hash=excluded.secret_hash,
                    expires_at=excluded.expires_at,
                    used_at=NULL""",
                (digest,),
            )
        # Única salida del secreto: terminal privada, nunca GitHub ni archivos.
        print("Código de activación (vence en 24 horas):")
        print(code)
        print("Usalo una sola vez en 'Primer ingreso' desde HTTPS.")
        return 0
    except Exception:
        print("No se pudo preparar la activación. Revisá PostgreSQL y migraciones.", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
