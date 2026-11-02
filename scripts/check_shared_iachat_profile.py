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


def check(
    env: dict[str, str] | None = None,
    *,
    expected_state_dir: str | Path = "/var/lib/go-ute-iachat",
) -> None:
    """Pin the labor SQLite volume to the systemd StateDirectory.

    The explicit expected path is for isolated tests; the executable entrypoint
    always uses the fixed production default, never an environment override.
    """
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
    expected = Path(expected_state_dir)
    if not expected.is_absolute() or expected == Path("/"):
        raise StageConfigError("invalid_expected_labor_state_dir")
    # The old check only required DB to be inside *any* configured root:
    # setting both paths to IAchat personal's volume could pass. Require the
    # service-owned volume, rejecting aliases, traversal and symlink roots.
    if root != expected or root.resolve() != expected:
        raise StageConfigError("labor_state_dir_must_match_service")
    root_real = root.resolve()
    db_real = database.resolve()
    if db_real == root_real or not db_real.is_relative_to(root_real):
        raise StageConfigError("chat_database_outside_labor_state_dir")
    if db_real.suffix.lower() not in (".db", ".sqlite", ".sqlite3"):
        raise StageConfigError("chat_database_file_required")

    # The staging process must not even possess the PostgreSQL writer DSN.
    # The SELECT-only role still requires live privilege verification before use.
    if cfg.get("GO_DATABASE_URL", "").strip():
        raise StageConfigError("writer_dsn_forbidden_during_staging")
    try:
        url = urlsplit(require("GO_WORK_READONLY_DSN"))
        port = url.port or 5432
    except ValueError as exc:
        raise StageConfigError("invalid_go_work_readonly_dsn") from exc
    if (url.scheme not in ("postgres", "postgresql") or not url.hostname
            or not url.username or not url.path or not 1 <= port <= 65535):
        raise StageConfigError("invalid_go_work_readonly_dsn")
    # The work ledger is on the Oracle VM. An arbitrary database hostname
    # could silently route labor queries to a personal or external server.
    # The SQL adapter also checks effective privileges at query time; this
    # local transport restriction is a separate preflight boundary.
    if url.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise StageConfigError("work_database_must_be_loopback")
    if url.username.lower() in ("postgres", "root"):
        raise StageConfigError("dedicated_readonly_database_role_required")

    for key in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "NVIDIA_API_KEY", "CLOUDFLARE_API_TOKEN"):
        if cfg.get(key, "").strip():
            raise StageConfigError("direct_provider_credentials_forbidden")



def verify_engine_inference_lock(backend_type=None) -> None:
    """Verify the *installed* IAchat engine refuses labor inference offline.

    A safe-looking environment file is insufficient if the installed IAchat
    revision predates the labor-profile guard. No network request can escape
    this probe, even when an incompatible backend is installed.
    """
    if backend_type is None:
        try:
            from iachat.backend import RouterFirstBackend
        except (ImportError, AttributeError) as exc:
            raise StageConfigError("shared_engine_missing_or_incompatible") from exc
        backend_type = RouterFirstBackend

    from unittest.mock import patch
    try:
        with patch("httpx.post", side_effect=StageConfigError("unexpected_router_network")):
            backend_type(
                url="http://127.0.0.1:8010", token="preflight-never-sent"
            ).answer([{"role": "user", "content": "offline guard probe"}])
    except RuntimeError as exc:
        if str(exc) == "go_router_inference_not_authorized":
            return
        raise StageConfigError("shared_engine_inference_guard_missing") from exc
    except Exception as exc:
        raise StageConfigError("shared_engine_inference_guard_missing") from exc
    raise StageConfigError("shared_engine_inference_guard_missing")

def main() -> int:
    try:
        check()
        verify_engine_inference_lock()
    except StageConfigError as exc:
        print("GO_SHARED_IACHAT_STAGE=blocked reason=" + str(exc))
        return 1
    print("GO_SHARED_IACHAT_STAGE=config_verified_no_inference_no_writes_no_network")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
