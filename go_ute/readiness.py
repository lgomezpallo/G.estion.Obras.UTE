"""Diagnóstico de integración sin exposición de secretos."""
import os

def inspect_configuration() -> dict:
    db = bool(os.getenv("GO_DATABASE_URL"))
    router_url = os.getenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    router_token = bool(os.getenv("GO_ROUTER_TOKEN"))
    auth = len(os.getenv("GO_SESSION_SECRET", "")) >= 48 and os.getenv("GO_PUBLIC_ORIGIN", "").startswith("https://")
    allowed_router = router_url.startswith(("http://127.0.0.1:", "http://localhost:", "https://"))
    return {"database_configured": db, "router_configured": router_token and allowed_router and os.getenv("GO_ROUTER_ENABLED") == "1",
            "session_auth_configured": auth, "production_auth_ready": auth}

def inspect_database() -> dict:
    from .db import connection
    with connection() as conn:
        tables = {r[0] for r in conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema=current_schema() AND table_name IN ('obras','propuestas','movimientos')"
        ).fetchall()}
        auth_tables = {r[0] for r in conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema=current_schema() AND table_name IN "
            "('go_auth_credentials','go_auth_bootstrap','go_auth_challenges')"
        ).fetchall()}
        enrolled = bool(conn.execute("SELECT 1 FROM go_auth_credentials LIMIT 1").fetchone()) if len(auth_tables) == 3 else False
        return {"database_reachable": True, "tables_ready": len(tables) == 3,
                "passkey_tables_ready": len(auth_tables) == 3,
                "passkey_enrolled": enrolled,
                "missing_tables": sorted({"obras", "propuestas", "movimientos"} - tables)}
