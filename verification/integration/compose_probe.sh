#!/bin/bash
set -euo pipefail
# Disposable rootless Linux Compose probe with generated, private fixture keys.
umask 077
cd "$(dirname "$0")/../.."
: "${MANDIVOICE_VERIFY_COMPOSE:?Explicit opt-in required}"
[[ $MANDIVOICE_VERIFY_COMPOSE == true ]]
[[ -z $(git status --porcelain) ]]
[[ $(git rev-parse HEAD) == "$MANDIVOICE_EXPECTED_REVISION" ]]
work=$(mktemp -d /tmp/mv-mounts.XXXXXXXX)
export MV_DB_PASSWORD_FILE=$work/db MV_EVIDENCE_KEY_FILE=$work/evidence MV_MARKET_KEY_FILE=$work/market MV_GOOGLE_ADC_FILE=$work/google APP_PORT=$(python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
export COMPOSE_PROJECT_NAME=mv-mount-$(basename "$work"|cut -d. -f2|tr '[:upper:]' '[:lower:]')
cat > "$work/check.yml" <<EOF
services:
  app:
    image: $COMPOSE_PROJECT_NAME:probe
  migrate:
    image: $COMPOSE_PROJECT_NAME:probe
EOF
compose_fixture(){
 docker compose -f docker-compose.yml -f compose.evidence.yaml -f compose.market.yaml -f compose.google.yaml -f "$work/check.yml" "$@"
}
cleanup_fixture(){
 compose_fixture down --volumes --timeout 3 > /dev/null 2>&1 || true
 docker image rm "$COMPOSE_PROJECT_NAME:probe" >/dev/null 2>&1 || true
 rm -rf -- "$work"
}
trap cleanup_fixture EXIT
mkdir "$work/source"
git archive HEAD | tar -x -C "$work/source"
cd "$work/source"
build_args=()
if [[ -f /etc/ssl/certs/ca-certificates.crt ]]; then
 build_args+=(--secret id=mv_cloud_ca,src=/etc/ssl/certs/ca-certificates.crt)
fi
docker build "${build_args[@]}" -t "$COMPOSE_PROJECT_NAME:probe" . >&2
python - <<'PY'
import os,secrets
from pathlib import Path
for field in ('MV_DB_PASSWORD_FILE','MV_EVIDENCE_KEY_FILE','MV_MARKET_KEY_FILE','MV_GOOGLE_ADC_FILE'):
 p=Path(os.environ[field])
 p.write_bytes(secrets.token_bytes(32) if 'EVIDENCE' in field else secrets.token_urlsafe(33).encode())
 p.chmod(0o400)
PY
docker run --rm --network none --user 0 --mount "type=bind,src=$work,dst=/staging" --entrypoint sh $COMPOSE_PROJECT_NAME:probe -c 'chown 10001:10001 /staging/db /staging/evidence /staging/market /staging/google'
compose_fixture config --quiet
compose_fixture up -d --no-build --wait --wait-timeout 100
compose_fixture exec -T app python - <<'PY'
from adapters.private_files import private_text,private_bytes
from adapters import evidence
from adapters.access import engine
from authorization.readback import ACTIONS
import os
assert evidence.ready() and len(ACTIONS)==12
assert private_text("AGMARKNET_API_KEY_FILE") and private_bytes("GOOGLE_APPLICATION_CREDENTIALS",100)
assert os.getuid()==10001
with engine.begin() as conn:
 assert conn.exec_driver_sql("select version_num from alembic_version").scalar_one()=="007"
 assert conn.exec_driver_sql("select count(*) from market_observations").scalar_one()>0
print('nonroot mounted key, runtime lexicon, PG migration and seed OK')
PY
docker inspect $(compose_fixture ps -aq) | python -c '
import json,sys
containers=json.load(sys.stdin)
for item in containers:
 s=item["Config"]["Labels"]["com.docker.compose.service"]
 env=item["Config"]["Env"]
 assert not any(e.startswith(("DATABASE_URL=","POSTGRES_PASSWORD=","AGMARKNET_API_KEY=")) for e in env)
 files={m["Destination"].split("/")[-1] for m in item["Mounts"] if m["Destination"].startswith("/run/secrets/") and not m["RW"]}
 assert files==dict(app={"db_password","evidence_key","google_adc","market_key"},migrate={"db_password","evidence_key"},db={"db_password"})[s],(s,files)
assert len(containers)==3
by_name={c["Config"]["Labels"]["com.docker.compose.service"]:c for c in containers}
migration=by_name["migrate"]["State"]
assert migration["ExitCode"]==0 and migration["Status"]=="exited"
assert by_name["app"]["State"]["StartedAt"]>=migration["FinishedAt"]
assert by_name["db"]["State"]["Health"]["Status"]=="healthy"
assert by_name["app"]["State"]["Health"]["Status"]=="healthy"
assert by_name["app"]["NetworkSettings"]["Ports"]["8010/tcp"][0]["HostIp"]=="127.0.0.1"
print("three services least-privilege mounts OK")'
