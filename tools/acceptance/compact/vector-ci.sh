#!/usr/bin/env bash
# This runs on a *separate* disposable database. No credentials, ports or volumes from a live stack.
set -euo pipefail
image=${1:?Usage: tools/acceptance/compact/vector-ci.sh <local OJ image>}
docker image inspect "$image" >/dev/null
umask 077
private=$(mktemp -d)
project=xmuoj-vector-$(openssl rand -hex 10)
# init-env writes only host-generated, shell-safe values. Do not source user-provided files.
python3 deploy/compact/init-env.py --disposable "$private/test.env"
source "$private/test.env"
export OJ_IMAGE="$image" POSTGRES_PASSWORD="$OJ_DB_ROOT"
ci_stack() {
    docker compose --env-file "$private/test.env" --project-name "$project" -f deploy/compact/compose.yaml "$@"
}
cleanup() {
    ci_stack down --volumes --timeout 8 >&2 || true
    rm -f "$private/test.env" "$private/results.log"
    rmdir "$private"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
ci_stack up -d --wait --wait-timeout 90 oj-postgres oj-redis
# Django creates test_xmuoj_disposable from template1 with its own migrations.
ci_stack exec -T oj-postgres psql -v ON_ERROR_STOP=1 -U postgres -d template1 -c 'CREATE EXTENSION vector'
ci_stack exec -T oj-postgres psql -v ON_ERROR_STOP=1 -U postgres -d template1 -At \
    -c "SELECT version(), datlocprovider, datcollate, datctype FROM pg_database WHERE datname = current_database()"
ci_stack exec -T oj-postgres getconf GNU_LIBC_VERSION
# These two source contracts are intentionally outside the production image. Stream them
# to the disposable test container so a remote Docker engine needs no bind mount.
COPYFILE_DISABLE=1 tar -cf - docs/openapi/knowledge-api-v1.yaml docs/schemas/knowledge-snapshot-schema-v1.json | \
ci_stack run --rm --no-deps -T --entrypoint sh -e OJ_ENV=dev -e OJ_HTTPS_MODE=off \
    -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD -e REDIS_HOST=oj-redis -e POSTGRES_HOST=oj-postgres backend -ec '
    umask 077
    tar -xf - -C /
    mkdir -p data/config
    python -c "import secrets, pathlib; pathlib.Path(\"data/config/secret.key\").write_text(secrets.token_urlsafe(48))"
    python manage.py test knowledge rag.test_vectors rag.test_readings --settings=oj.settings --noinput --verbosity 2
    ' 2>&1 | tee "$private/results.log" | tail -17
grep -E 'test_public_projection_filters_and_admin_counts_are_consistent .* \.\.\. ok$' "$private/results.log"
if grep -Eiq 'skipped|^Ran 0 tests' "$private/results.log"; then
    echo "Expected all knowledge and vector tests to run" >&2
    rm -f "$private/results.log"
    exit 1
fi
rm -f "$private/results.log"
