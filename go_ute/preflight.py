"""Diagnóstico seguro de dependencias: no escribe datos ni invoca modelos."""
import os
import sys
from urllib.parse import urlparse

def inspect_config(environ=None):
    env = os.environ if environ is None else environ
    failures = []
    database = env.get("GO_DATABASE_URL", "")
    parsed = urlparse(database)
    if parsed.scheme not in ("postgresql", "postgres") or not parsed.hostname:
        failures.append("GO_DATABASE_URL inválida o ausente")
    router = env.get("GO_ROUTER_URL", "")
    if not (router.startswith("https://") or router.startswith("http://127.0.0.1:") or router.startswith("http://localhost:")):
        failures.append("GO_ROUTER_URL inválida o insegura")
    if not env.get("GO_ROUTER_TOKEN"):
        failures.append("GO_ROUTER_TOKEN ausente")
    if len(env.get("GO_SESSION_SECRET", "")) < 48:
        failures.append("GO_SESSION_SECRET ausente o demasiado corto")
    if not env.get("GO_GOOGLE_CLIENT_ID"):
        failures.append("GO_GOOGLE_CLIENT_ID ausente")
    if not env.get("GO_ALLOWED_GOOGLE_SUBS"):
        failures.append("GO_ALLOWED_GOOGLE_SUBS ausente")
    if not env.get("GO_PUBLIC_ORIGIN", "").startswith("https://"):
        failures.append("GO_PUBLIC_ORIGIN requiere HTTPS")
    return failures

def main():
    failures = inspect_config()
    if failures:
        for error in failures:
            print("ERROR:", error)
        return 1
    print("Configuración básica válida; pendiente verificación en vivo.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
