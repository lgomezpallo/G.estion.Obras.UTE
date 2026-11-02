#!/usr/bin/env bash
# Install the reviewed G.O. IAchat second instance on the CORRECT Oracle host.
# Run only from an explicitly authorized oracle-production SSH session.
# Never installs secrets, touches the existing 8000/8020 services, or changes Caddy.
set -Eeuo pipefail

fail() { printf 'GO_STAGE_INSTALL=blocked reason=%s\n' "$1" >&2; return 1; }
[[ $EUID -eq 0 ]] || fail root_required
[[ $# -eq 2 ]] || fail usage_archive_and_sha256_required
archive=$1
expected=$2
[[ -f "$archive" && ! -L "$archive" ]] || fail archive_missing_or_symlink
[[ "$expected" =~ ^[0-9a-f]{64}$ ]] || fail invalid_expected_sha256
actual=$(sha256sum "$archive" | awk '{print $1}')
[[ "$actual" == "$expected" ]] || fail archive_sha256_mismatch

# Stop before ANY write unless the dedicated labor configuration already exists.
envfile=/etc/go-ute/iachat-stage.env
[[ -f "$envfile" && ! -L "$envfile" ]] || fail labor_environment_missing
[[ $(stat -c %U "$envfile") == root ]] || fail labor_environment_not_root_owned
mode=$(stat -c %a "$envfile")
[[ "$mode" == 600 || "$mode" == 640 ]] || fail labor_environment_permissions
if [[ "$mode" == 640 ]]; then
  [[ $(stat -c %G "$envfile") == go-ute ]] || fail labor_environment_group
fi
id go-ute >/dev/null 2>&1 || fail labor_service_account_missing
command -v systemctl >/dev/null || fail systemd_required
command -v python3 >/dev/null || fail python_required
command -v curl >/dev/null || fail curl_required
if systemctl is-active --quiet go-ute-iachat-stage.service; then
  fail stage_already_running_refuse_replacement
fi
target=/opt/go-ute-iachat
unit=/etc/systemd/system/go-ute-iachat-stage.service
state=/var/lib/go-ute-iachat
[[ ! -L "$target" && ! -L "$unit" && ! -L "$state" ]] || fail stage_path_symlink
# Any existing labor data requires an explicit separate backup/reconciliation.
if [[ -d "$state" && -n $(ls -A "$state") ]]; then
  fail existing_stage_state_requires_review
fi

# The archive is produced by the pinned IAchat/G.O. CI bundle.
# Reject traversal and symlinks before extraction.
tar -tzf "$archive" | awk '
  /^[/]/ || /(^|\/)\.\.(\/|$)/ { bad=1 }
  END { exit bad }
' || fail unsafe_archive_paths
backup=$(mktemp -d /var/backups/go-ute-iachat.XXXXXXXX)
chmod 700 "$backup"
candidate=$(mktemp -d /opt/.go-ute-iachat.XXXXXXXX)
activated=0
previous_code=0
previous_unit=0
unit_was_enabled=0
if systemctl is-enabled --quiet go-ute-iachat-stage.service 2>/dev/null; then
  unit_was_enabled=1
fi
rollback() {
  rc=$?
  trap - ERR
  if [[ "$activated" == 1 ]]; then
    systemctl stop go-ute-iachat-stage.service >/dev/null 2>&1 || true
    if [[ "$previous_unit" == 1 ]]; then
      cp -a "$backup/previous-unit" "$unit"
    else
      rm -f "$unit"
    fi
    if [[ -e "$target" ]]; then
      mv "$target" "$backup/failed-new-code"
    fi
    if [[ "$previous_code" == 1 ]]; then
      mv "$backup/previous-code" "$target"
    fi
    systemctl daemon-reload >/dev/null 2>&1 || true
    # Restore the previous enablement state, including on a failed first install.
    systemctl disable go-ute-iachat-stage.service >/dev/null 2>&1 || true
    if [[ "$unit_was_enabled" == 1 ]]; then
      systemctl enable go-ute-iachat-stage.service >/dev/null 2>&1 || true
    fi
  fi
  printf 'GO_STAGE_INSTALL=failed_rolled_back code=%s backup_preserved=%s\n' "$rc" "$backup" >&2
  exit "$rc"
}
trap rollback ERR
trap 'if [[ -d "$candidate" ]]; then rm -rf "$candidate"; fi' EXIT

tar -xzf "$archive" -C "$candidate" --no-same-owner --no-same-permissions
[[ -z $(find "$candidate" -type l -print -quit) ]] || fail bundle_symlink_forbidden
for required in iachat/app.py go_ute/flexible.py scripts/check_shared_iachat_profile.py go-ute-iachat-stage.service pyproject.toml; do
  [[ -f "$candidate/$required" ]] || fail bundle_missing_required_file
done
grep -Fq '127.0.0.1 --port 8021' "$candidate/go-ute-iachat-stage.service" || fail stage_not_loopback_8021
# Validate the existing root-owned systemd environment without printing values,
# connecting to PostgreSQL, importing the app, or sending inference.
python3 - "$envfile" "$candidate/scripts/check_shared_iachat_profile.py" <<'PY'
import importlib.util
import shlex
import sys
from pathlib import Path

cfg = {}
for raw in Path(sys.argv[1]).read_text().splitlines():
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    if line.startswith("export "):
        line = line[7:]
    key, sep, value = line.partition("=")
    if not sep:
        raise SystemExit("GO_STAGE_ENV_PREFLIGHT=invalid_line")
    parts = shlex.split(value.strip(), comments=False)
    if len(parts) != 1:
        raise SystemExit("GO_STAGE_ENV_PREFLIGHT=invalid_value")
    cfg[key.strip()] = parts[0]
spec = importlib.util.spec_from_file_location("stage_preflight", sys.argv[2])
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)
try:
    stage.check(cfg)
except stage.StageConfigError as exc:
    raise SystemExit("GO_STAGE_ENV_PREFLIGHT=blocked reason=" + str(exc)) from None
print("GO_STAGE_ENV_PREFLIGHT=passed_no_secrets_printed")
PY
chmod 755 "$candidate"
# Python venv entrypoints embed absolute paths in their shebangs. Creating
# .venv in the temporary candidate and then moving it to /opt breaks uvicorn
# (and pip), even if imports succeeded before the move. Build only at the
# FINAL path, while rollback is armed, so systemd can execute the entrypoint.
if [[ -e "$unit" ]]; then
  cp -a "$unit" "$backup/previous-unit"
  previous_unit=1
fi
if [[ -e "$target" ]]; then
  mv "$target" "$backup/previous-code"
  previous_code=1
fi
mv "$candidate" "$target"
activated=1
python3 -m venv "$target/.venv"
"$target/.venv/bin/python" -m pip install --disable-pip-version-check --quiet "$target"
"$target/.venv/bin/python" -c 'from importlib.util import find_spec; assert find_spec("iachat.app") and find_spec("go_ute.flexible")' || fail installed_engine_import_paths_missing
# Verify the actual systemd entrypoint exists and its interpreter points to
# the final installation, not the temporary candidate directory.
[[ -x "$target/.venv/bin/uvicorn" ]] || fail uvicorn_entrypoint_missing
[[ $(head -n 1 "$target/.venv/bin/uvicorn") == "#!$target/.venv/bin/python"* ]] || fail uvicorn_entrypoint_wrong_venv
install -o root -g root -m 0644 "$target/go-ute-iachat-stage.service" "$unit"
systemctl daemon-reload
systemctl start go-ute-iachat-stage.service

healthy=0
for attempt in $(seq 1 20); do
  # A JSON body alone is not proof of HTTP 200. Capture status separately.
  if response=$(curl --silent --show-error --max-time 2 --write-out '\n%{http_code}' http://127.0.0.1:8021/health 2>/dev/null) &&
    [[ ${response##*
    healthy=1
    break
  fi
  sleep 1
done
[[ "$healthy" == 1 ]] || fail health_8021_not_ok
ss -ltnH | awk '$4 ~ /127\.0\.0\.1:8021$/ {found=1} END {exit !found}' || fail stage_not_listening_on_loopback
[[ $(systemctl is-active go-ute-iachat-stage.service) == active ]] || fail stage_service_not_active
# A successful start must survive a reboot; enabling is done only AFTER health.
systemctl enable go-ute-iachat-stage.service
systemctl is-enabled --quiet go-ute-iachat-stage.service || fail stage_not_enabled
trap - ERR
printf 'GO_STAGE_INSTALL=health_200_verified_enabled profile=go-ute port=8021 backup=%s\n' "$backup"
\n'} == 200 ]] &&
    printf '%s' "${response%
    healthy=1
    break
  fi
  sleep 1
done
[[ "$healthy" == 1 ]] || fail health_8021_not_ok
ss -ltnH | awk '$4 ~ /127\.0\.0\.1:8021$/ {found=1} END {exit !found}' || fail stage_not_listening_on_loopback
[[ $(systemctl is-active go-ute-iachat-stage.service) == active ]] || fail stage_service_not_active
trap - ERR
printf 'GO_STAGE_INSTALL=health_200_verified profile=go-ute port=8021 backup=%s\n' "$backup"
\n'*}" | python3 -c 'import json,sys; x=json.load(sys.stdin); assert x.get("status")=="ok" and x.get("component")=="iachat" and x.get("storage")=="sqlite"'; then
    healthy=1
    break
  fi
  sleep 1
done
[[ "$healthy" == 1 ]] || fail health_8021_not_ok
ss -ltnH | awk '$4 ~ /127\.0\.0\.1:8021$/ {found=1} END {exit !found}' || fail stage_not_listening_on_loopback
[[ $(systemctl is-active go-ute-iachat-stage.service) == active ]] || fail stage_service_not_active
trap - ERR
printf 'GO_STAGE_INSTALL=health_200_verified profile=go-ute port=8021 backup=%s\n' "$backup"
