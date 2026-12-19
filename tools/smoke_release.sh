#!/usr/bin/env bash
# Isolated production-image smoke test. No host ports, external Judge or persistent volumes.
set -euo pipefail
image=${1:?Usage: tools/smoke_release.sh <locally built image>}
docker image inspect "$image" >/dev/null
network=xmuoj-smoke-$(openssl rand -hex 8)
app='' db='' cache='' network_id=''
cleanup() {
    for id in "$app" "$db" "$cache"; do
        if [[ -n "$id" ]]; then docker rm -fv "$id" >/dev/null || true; fi
    done
    if [[ -n "$network_id" ]]; then docker network rm "$network_id" >/dev/null || true; fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM
network_id=$(docker network create --internal "$network")
export POSTGRES_DB=smoke POSTGRES_USER=smoke
POSTGRES_PASSWORD=$(openssl rand -hex 32)
DJANGO_SUPERUSER_PASSWORD=$(openssl rand -hex 32)
export POSTGRES_PASSWORD DJANGO_SUPERUSER_PASSWORD
db=$(docker run -d --network "$network" --network-alias oj-postgres --tmpfs /var/lib/postgresql/data:rw,size=256m -e POSTGRES_DB -e POSTGRES_USER -e POSTGRES_PASSWORD postgres:16-alpine)
cache=$(docker run -d --network "$network" --network-alias oj-redis --tmpfs /data:rw,size=32m redis:7-alpine)
for i in {1..30}; do
    if [[ "$(docker inspect -f '{{.State.Running}}' "$db")" != true ]]; then
        docker logs --tail 12 "$db" >&2
        exit 1
    fi
    if docker exec "$db" pg_isready -h 127.0.0.1 -U smoke -d smoke >/dev/null; then break; fi
    sleep 1
done
docker exec "$db" pg_isready -h 127.0.0.1 -U smoke -d smoke
docker exec "$cache" redis-cli ping | grep -Fx PONG
app=$(docker run -d --network "$network" --tmpfs /data:rw,size=128m -e MAX_WORKER_NUM=1 -e POSTGRES_DB -e POSTGRES_USER -e POSTGRES_PASSWORD -e DJANGO_SUPERUSER_PASSWORD "$image")
unset POSTGRES_PASSWORD DJANGO_SUPERUSER_PASSWORD
for i in {1..60}; do
    status=$(docker inspect -f '{{if .State.Running}}{{.State.Health.Status}}{{else}}stopped{{end}}' "$app")
    if [[ "$status" = healthy || "$status" = stopped ]]; then break; fi
    sleep 2
done
if [[ "$status" != healthy ]]; then
    docker logs --tail 24 "$app" >&2
    docker exec "$app" supervisorctl -c /app/deploy/supervisord.conf status || true
    exit 1
fi
docker exec "$app" python manage.py migrate --check
docker exec "$app" python deploy/health_check.py
# Only the test container's loopback is used. Its certificate is generated at boot.
docker exec -i "$app" python - <<'PY'
import http.client
import json
from pathlib import Path
import re
import ssl

assert not Path("/app/data/config/secret.key").exists()
assert (Path("/data/config/secret.key").stat().st_mode & 0o777) == 0o600
assert not list(Path("/app/data/test_case").glob("*/info"))
context = ssl._create_unverified_context()


def get(path, expected=200, tls=True):
    client = (http.client.HTTPSConnection("127.0.0.1", 1443, context=context, timeout=10) if tls
              else http.client.HTTPConnection("127.0.0.1", 8000, timeout=10))
    client.request("GET", path)
    response = client.getresponse()
    body = response.read()
    client.close()
    assert response.status == expected, (path, response.status)
    if tls:
        assert "max-age=" in response.headers.get("Strict-Transport-Security", ""), path
    print("HTTPS" if tls else "HTTP", path, response.status)
    return body


get("/", 308, tls=False)
for route in ("/user-home?tab=learning-feedback", "/admin/"):
    html = get(route).decode()
    assert "__STATIC_CDN_HOST__" not in html
    asset = re.search(r'<script[^>]+src="(/[^"]+\.js)"', html)
    assert asset, route
    javascript = get(asset.group(1))
    assert len(javascript) > 500 and b"<!doctype" not in javascript[:100].lower()
assert json.loads(get("/api/website"))["error"] is None
assert json.loads(get("/api/learning/review", 401))["error"]
print("Release smoke passed")
PY
