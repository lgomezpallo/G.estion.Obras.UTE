"""Second IAchat instance staging guard; no credentials or network required."""
from pathlib import Path
import importlib.util
import pytest

spec = importlib.util.spec_from_file_location(
    "stage", Path(__file__).resolve().parents[1] / "scripts" / "check_shared_iachat_profile.py"
)
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)


def configured(tmp_path):
    root = tmp_path / "labor"
    return {
        "IACHAT_PROFILE": "go-ute", "IACHAT_BACKEND": "router",
        "GO_ROUTER_INFERENCE_ENABLED": "0", "GO_WORK_WRITE_ENABLED": "0",
        "ROUTER_URL": "http://127.0.0.1:8010", "ROUTER_TOKEN": "test-only",
        "IACHAT_PUBLIC_ORIGIN": "https://go-ute.duckdns.org",
        "IACHAT_AUTH_SECRET": "labor-secret-for-test-only-32-characters",
        "IACHAT_GOOGLE_CLIENT_ID": "test-client", "IACHAT_GOOGLE_CLIENT_SECRET": "test-secret",
        "IACHAT_GOOGLE_ALLOWED_SUBS": "test-subject",
        "GO_LABOR_STATE_DIR": str(root), "IACHAT_DB": str(root / "conversations.sqlite3"),
        "GO_WORK_READONLY_DSN": "postgresql://reader:secret@127.0.0.1:5432/go_ute",
    }


def test_valid_staging_configuration_has_no_side_effects(tmp_path):
    cfg = configured(tmp_path)
    stage.check(cfg)
    assert not (tmp_path / "labor").exists()


@pytest.mark.parametrize("changes", [
    {"IACHAT_PROFILE": "personal"},
    {"IACHAT_BACKEND": "integrated"},
    {"GO_ROUTER_INFERENCE_ENABLED": "1"},
    {"GO_WORK_WRITE_ENABLED": "1"},
    {"ROUTER_URL": "https://openrouter.ai"},
    {"IACHAT_PUBLIC_ORIGIN": "https://iachat.duckdns.org"},
    {"IACHAT_AUTH_SECRET": "short"},
    {"IACHAT_GOOGLE_ALLOWED_SUBS": ""},
    {"GO_DATABASE_URL": "postgresql://writer:secret@127.0.0.1:5432/go_ute"},
    {"GO_WORK_READONLY_DSN": "postgresql://reader:secret@127.0.0.1:invalid/go_ute"},
    {"IACHAT_DB": "/var/lib/iachat/iachat.db"},
    {"GROQ_API_KEY": "do-not-inherit"},
])
def test_fail_closed_for_cross_profile_paid_or_writable_configuration(tmp_path, changes):
    cfg = configured(tmp_path) | changes
    with pytest.raises(stage.StageConfigError):
        stage.check(cfg)


def test_reject_symlink_out_of_labor_state(tmp_path):
    root = tmp_path / "labor"
    root.mkdir()
    (root / "leak.db").symlink_to(tmp_path / "personal.db")
    cfg = configured(tmp_path) | {"IACHAT_DB": str(root / "leak.db")}
    with pytest.raises(stage.StageConfigError, match="outside_labor_state_dir"):
        stage.check(cfg)


def test_staging_unit_keeps_current_service_untouched():
    unit = (Path(__file__).resolve().parents[1] / "deploy" / "go-ute-iachat-stage.service").read_text()
    assert "--host 127.0.0.1 --port 8021" in unit
    assert "EnvironmentFile=/etc/go-ute/iachat-stage.env" in unit
    assert "ExecStartPre=" in unit and "check_shared_iachat_profile.py" in unit
    assert "ReadWritePaths=/var/lib/go-ute-iachat" in unit
    assert "go-ute.service" not in [line.strip() for line in unit.splitlines() if line.startswith("ExecStart=")]
