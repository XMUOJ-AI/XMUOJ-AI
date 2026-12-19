#!/usr/bin/env bash
# Run only with disposable, internal Docker networks. No host mount or published port.
set -euo pipefail
mode=${1:?Usage: run.sh judge|rag <application image>}
image=${2:?Provide the locally built image}
case "$mode" in
    judge) service='registry.cn-hongkong.aliyuncs.com/oj-image/judge:1.6.1' ;;
    rag) service='milvusdb/milvus:v2.6.6'; docker image inspect xmuoj-bge:smoke >/dev/null ;;
    *) exit 2 ;;
esac
base=$(cd "$(dirname "$0")" && pwd)
for tag in "$image" postgres:16-alpine redis:7-alpine "$service"; do
    docker image inspect "$tag" --format '{{.Id}} {{.Architecture}} {{.RepoTags}}' >&2
done
run_id=xmuoj-$(openssl rand -hex 10)
net='' dbnet='' cases='' app='' db='' redis='' provider='' encoder=''
cleanup() {
    local id
    for id in "$provider" "$encoder" "$app" "$db" "$redis"; do
        if [[ -n "$id" ]]; then docker rm -fv "$id" >/dev/null || true; fi
    done
    if [[ -n "$cases" ]]; then docker volume rm "$cases" >/dev/null || true; fi
    for id in "$net" "$dbnet"; do
        if [[ -n "$id" ]]; then docker network rm "$id" >/dev/null || true; fi
    done
}
trap cleanup EXIT
trap 'exit 130' INT TERM
net=$(docker network create --internal "$run_id-provider")
dbnet=$(docker network create --internal "$run_id-data")
cases=$(docker volume create)
export POSTGRES_DB=xmuoj_disposable POSTGRES_USER=smoke
POSTGRES_PASSWORD=$(openssl rand -hex 24)
DJANGO_SUPERUSER_PASSWORD=$(openssl rand -hex 24)
JUDGE_SERVER_TOKEN=$(openssl rand -hex 32)
export POSTGRES_PASSWORD DJANGO_SUPERUSER_PASSWORD JUDGE_SERVER_TOKEN
db=$(docker run -d --network "$dbnet" --network-alias oj-postgres --tmpfs /var/lib/postgresql/data:rw,size=256m \
    -e POSTGRES_DB -e POSTGRES_USER -e POSTGRES_PASSWORD postgres:16-alpine)
redis=$(docker run -d --network "$dbnet" --network-alias oj-redis --tmpfs /data:rw,size=32m redis:7-alpine)
for i in {1..45}; do
    if docker exec "$db" pg_isready -h 127.0.0.1 -U smoke -d "$POSTGRES_DB" >/dev/null; then break; fi
    sleep 1
done
docker exec "$db" pg_isready -h 127.0.0.1 -U smoke -d "$POSTGRES_DB" >&2
docker exec "$redis" redis-cli ping | grep -Fx PONG >&2
app=$(docker create --network "$dbnet" --tmpfs /data:rw,size=128m -v "$cases:/data/test_case" \
    -e MAX_WORKER_NUM=1 -e POSTGRES_DB -e POSTGRES_USER -e POSTGRES_PASSWORD \
    -e DJANGO_SUPERUSER_PASSWORD -e DJANGO_SUPERUSER_USERNAME=smoke_root -e JUDGE_SERVER_TOKEN \
    --entrypoint /bin/sh "$image" -ec '
        mkdir -p /data/ssl
        openssl req -x509 -newkey rsa:2048 -nodes -keyout /data/ssl/server.key -out /data/ssl/server.crt \
            -days 1 -subj /CN=localhost -addext subjectAltName=DNS:localhost,IP:127.0.0.1 2>/dev/null
        exec /app/deploy/entrypoint.sh')
unset POSTGRES_PASSWORD DJANGO_SUPERUSER_PASSWORD
docker network connect --alias backend "$net" "$app"
docker start "$app" >/dev/null
if [[ "$mode" == "rag" ]]; then
    encoder=$(docker run -d --network "$net" --network-alias encoder --read-only --tmpfs /tmp:rw,size=16m \
        --cap-drop ALL --security-opt no-new-privileges xmuoj-bge:smoke)
    provider=$(docker run -d --network "$net" --network-alias milvus \
        -e ETCD_USE_EMBED=true -e ETCD_DATA_DIR=/var/lib/milvus/etcd -e ETCD_CONFIG_PATH=/tmp/etcd.yaml \
        -e COMMON_STORAGETYPE=local -e DEPLOY_MODE=STANDALONE --entrypoint /bin/sh "$service" -ec '
            printf "%s\n" "listen-client-urls: http://127.0.0.1:2379" "advertise-client-urls: http://127.0.0.1:2379" > /tmp/etcd.yaml
            exec milvus run standalone')
fi
for i in {1..90}; do
    status=$(docker inspect -f '{{if .State.Running}}{{.State.Health.Status}}{{else}}stopped{{end}}' "$app")
    if [[ "$status" == healthy || "$status" == stopped ]]; then break; fi
    sleep 1
done
[[ "$status" == healthy ]] || { echo "Application failed to start" >&2; exit 1; }
if [[ "$mode" == "judge" ]]; then
    export TOKEN="$JUDGE_SERVER_TOKEN"
    provider=$(docker run -d --network "$net" --network-alias judge --hostname judge \
        -e TOKEN -e SERVICE_URL=http://judge:8080 -e BACKEND_URL=http://backend:8000/api/judge_server_heartbeat/ \
        -v "$cases:/test_case:ro" -v /judger -v /log "$service")
    unset TOKEN
    docker exec -i -u 900:903 "$app" sh -c 'cat >/tmp/graph-demo.zip' < "$base/../../docs/examples/graph-demo.zip"
else
    docker exec -i -u 900:903 "$app" sh -c 'cat >/tmp/graph.json' < "$base/../retrieval/graph.json"
    for i in {1..90}; do
        if docker exec "$app" curl -fsS -m 2 http://milvus:9091/healthz >/dev/null 2>&1; then break; fi
        sleep 1
    done
    docker exec "$app" curl -fsS -m 2 http://milvus:9091/healthz >/dev/null
fi
unset JUDGE_SERVER_TOKEN
docker exec -i -u 900:903 -e XMUOJ_ACCEPTANCE="$mode" "$app" python - < "$base/$mode.py"

# Report whole-container high-water marks separately from latency and retrieval quality.
if [[ "$mode" == "rag" ]]; then
    for role in encoder provider app db; do
        peak=$(docker exec "${!role}" cat /sys/fs/cgroup/memory.peak 2>/dev/null || true)
        if [[ "$peak" =~ ^[0-9]+$ ]]; then echo "$role memory.peak $peak bytes" >&2; fi
    done
fi
