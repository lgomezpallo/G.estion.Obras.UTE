"""Non-mutating preflight for staging the SAME IAchat app as a separate G.O. instance.

This does not start services, connect to PostgreSQL, invoke Router, or touch
production files. A passing preflight is not proof of provider pricing or DB grants.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit


class StageConfigError(ValueError):
    pass


def check(env: dict[str, str] | None = None) -> None:
    cfg = os.environ if env is None else env

    def require(name: str) -> str:
        value = cfg.get(name, "").strip()
        if not value:
            raise StageConfigError("missing_" + name.lower())
        return value

    if require("IACHAT_PROFILE") != "go-ute":
        raise StageConfigError("labor_profile_required")
    if require("IACHAT_BACKEND") != "router":
        raise StageConfigError("shared_router_backend_required")
    if cfg.get("GO_ROUTER_INFERENCE_ENABLED", "0").strip() != "0":
        raise StageConfigError("inference_must_remain_disabled_during_staging")
    if cfg.get("GO_WORK_WRITE_ENABLED", "0").strip() != "0":
        raise StageConfigError("official_writes_must_remain_disabled_during_staging")
    if require("ROUTER_URL").rstrip("/") not in (
        "http://127.0.0.1:8010", "http://localhost:8010"
    ):
        raise StageConfigError("router_must_be_loopback")
    require("ROUTER_TOKEN")
    if require("IACHAT_PUBLIC_ORIGIN") != "https://go-ute.duckdns.org":
        raise StageConfigError("dedicated_public_origin_required")
    if len(require("IACHAT_AUTH_SECRET")) < 32:
        raise StageConfigError("dedicated_session_secret_too_short")
    require("IACHAT_GOOGLE_CLIENT_ID")
    require("IACHAT_GOOGLE_CLIENT_SECRET")
    if not [s for s in require("IACHAT_GOOGLE_ALLOWED_SUBS").split(",") if s.strip()]:
        raise StageConfigError("google_subject_allowlist_required")

    root = Path(require("GO_LABOR_STATE_DIR"))
    database = Path(require("IACHAT_DB"))
    if not root.is_absolute() or not database.is_absolute() or root == Path("/"):
        raise StageConfigError("dedicated_absolute_state_paths_required")
    root_real = root.resolve()
    db_real = database.resolve()
    if db_real == root_real or not db_real.is_relative_to(root_real):
        raise StageConfigError("chat_database_outside_labor_state_dir")
    if db_real.suffix.lower() not in (".db", ".sqlite", ".sqlite3"):
        raise StageConfigError("chat_database_file_required")

    # Different database identities are mandatory, but privileges still need
    # a live PostgreSQL SELECT-only check before enabling work reads.
    def identity(name: str) -> tuple[str, str, str, str]:
        try:
            url = urlsplit(require(name))
            port = str(url.port or 5432)
        except ValueError as exc:
            raise StageConfigError("invalid_" + name.lower()) from exc
        if url.scheme not in ("postgres", "postgresql") or not url.hostname or not url.username or not url.path:
            raise StageConfigError("invalid_" + name.lower())
        return url.hostname, port, url.path, url.username

    reader = identity("GO_WORK_READONLY_DSN")
    writer = identity("GO_DATABASE_URL")
    if reader[:3] != writer[:3] or reader[3] == writer[3]:
        raise StageConfigError("separate_readonly_postgres_role_required")

    for key in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "NVIDIA_API_KEY", "CLOUDFLARE_API_TOKEN"):
        if cfg.get(key, "").strip():
            raise StageConfigError("direct_provider_credentials_forbidden")


def main() -> int:
    try:
        check()
    except StageConfigError as exc:
        print("GO_SHARED_IACHAT_STAGE=blocked reason=" + str(exc))
        return 1
    print("GO_SHARED_IACHAT_STAGE=config_verified_no_inference_no_writes_no_network")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
