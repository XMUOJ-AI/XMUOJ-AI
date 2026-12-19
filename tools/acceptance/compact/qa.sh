#!/usr/bin/env bash
# Run from the repository root, using a *fresh*, disposable QA project on a private Docker host.
set -euo pipefail
umask 077
private=${1:?Usage: tools/acceptance/compact/qa.sh /private/qa.env <action> [args]}
action=${2:?Missing acceptance action}
shift 2
qa=tools/acceptance/compact
test -r "$private" && test -f "$qa/common.py" || { echo "Check the environment file and repository root" >&2; exit 1; }

# Check the resolved settings, including shell overrides. Never write or display the config.
unset COMPOSE_PROFILES
stack() {
    docker compose --env-file "$private" -f deploy/compact/compose.yaml -f "$qa/measure.yaml" --profile semantic "$@"
}
full() { stack --profile judge "$@"; }
project=$(full config --format json | python3 -c '
import json, re, sys
c = json.load(sys.stdin)
name = c["name"]
env = c["services"]["backend"]["environment"]
if (not re.fullmatch("xmuoj-qa(-[a-z0-9]+)*", name)
    or env["POSTGRES_DB"] != "xmuoj_disposable" or env["DJANGO_SUPERUSER_USERNAME"] != "smoke_root"
    or env.get("AGENT_MODEL_URL") or env.get("AGENT_MODEL_API_KEY") or str(env["AGENT_DAILY_CALL_LIMIT"]) != "0"
    or not all(v["name"].startswith(name+"_") and not v.get("external") for v in c["volumes"].values())):
    raise SystemExit("Use only a disposable xmuoj-qa project with synthetic data and no live provider")
print(name)')
execute() { full exec -T -u 900:903 backend "$@"; }
stage() {
    execute mkdir -p /tmp/qa
    for src in "$qa"/*.py tools/problem_batch/starter/submissions.py docs/examples/{starter-20.zip,graph-demo.zip,starter-readings.json,starter-errors.json,prerequisites-5.zip,prerequisites-errors.json}; do
        execute sh -c "cat > /tmp/qa/$(basename "$src")" < "$src"
    done
}
run() {
    full exec -T -u 900:903 -e XMUOJ_ACCEPTANCE=compact -e PYTHONPATH=/tmp/qa:/app backend python -u "/tmp/qa/$1.py" "${@:2}"
}
local_port() {
    full config --format json | python3 -c '
import json, sys
ports = json.load(sys.stdin)["services"]["backend"]["ports"]
if len(ports) != 1 or ports[0]["host_ip"] != "127.0.0.1" or ports[0]["target"] != 1443:
    raise SystemExit("Browser tests and walkthrough require a loopback port")
print(int(ports[0]["published"]))'
}
browser_check() {
    local port
    port=$(local_port)
    node -e "require('./$qa/browser/node_modules/playwright')"
    # No account, session or solution is written to a file. Only the final audit emits results.
    run browser_fixture prepare "$1" | node "$qa/browser/check.cjs" "$port" | run browser_fixture verify "$1"
}
load_vectors() {
    : "${MODEL_DIR:?Specify the private BGE model directory}"
    local dir
    dir=$(mktemp -d)
    execute python manage.py rag_vectors export > "$dir/source"
    "${ENCODER_PY:-python3}" tools/retrieval/encode.py "$MODEL_DIR" "$dir/source" "$dir/encoded" --cache "$dir/cache.sqlite" >&2
    execute python manage.py rag_vectors load < "$dir/encoded" >&2
    execute python manage.py rag_vectors load < "$dir/encoded" | grep -Fx 'Loaded 0 vectors' >&2
    execute python manage.py rag_vectors export > "$dir/remaining"
    test ! -s "$dir/remaining"
    rm -f "$dir"/{source,encoded,cache.sqlite,remaining}
    rmdir "$dir"
}
# Parse the dispatch and its exit as a single compound command. A long-running
# job must not resume reading the tail of this file after a local edit.
{
case "$action" in
    up-base) stack up -d --wait --wait-timeout 210 >&2 ;;
    up) full up -d --wait --wait-timeout 210 >&2 ;;
    status) full ps -a ;;
    stop) full stop --timeout 45 ;;
    down)
        # Retire only a stopped acceptance project. Do not forward any volume-removal flags.
        if (( $# )); then echo 'Usage: down (keeps volumes)' >&2; exit 2; fi
        running=$(docker ps -q --filter "label=com.docker.compose.project=$project")
        if [[ -n "$running" ]]; then echo 'Stop the acceptance project first' >&2; exit 1; fi
        full down --timeout 45
        ;;
    seed|judge) stage; run starter "$action" ;;
    expand|check-expansion) stage; run expand "$action" ;;
    compiled|patterns|recommendations) stage; run "$action" ;;
    walkthrough)
        stage
        port=$(local_port)
        account="$(dirname "$private")/$project.student.txt"
        python3 - "$account" <<'PYTHON'
import os, pathlib, secrets, stat, sys
path = pathlib.Path(sys.argv[1])
if path.resolve().is_relative_to(pathlib.Path.cwd().resolve()):
    raise SystemExit("Keep the environment file and student account outside the repository")
if path.is_symlink():
    raise SystemExit("Use a private regular file")
try:
    with path.open("x", encoding="utf-8") as handle:
        handle.write("学生账号 demo_learner\n学生密码 "+secrets.token_hex(14)+"\n")
except FileExistsError:
    st = path.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_nlink != 1:
        raise SystemExit("Expected your own regular file with mode 0600")
PYTHON
        run walkthrough "$port" < "$account"
        echo "Local practice: https://127.0.0.1:$port/user-home?tab=learning-feedback" >&2
        echo "Private learner account: $account" >&2
        ;;
    vectors) load_vectors ;;
    semantic)
        for file in graph.json graph-labels.json; do execute sh -c "cat > /tmp/$file" < "tools/retrieval/$file"; done
        execute python - seed < tools/acceptance/semantic.py >&2
        load_vectors
        execute python - evaluate < tools/acceptance/semantic.py
        ;;
    base|mixed|burst|readings)
        stage
        # Measure in the Linux guest, never the desktop's memory statistics.
        if [[ -n "${QA_COLIMA_PROFILE:-}" ]]; then
            colima ssh --profile "$QA_COLIMA_PROFILE" -- python3 -u - "$project" "$action" "$@" < "$qa/vm_measure.py"
        else
            python3 "$qa/vm_measure.py" "$project" "$action" "$@"
        fi
        ;;
    browser) stage; browser_check browser ;;
    capture|reminder)
        # Exit with generation disabled even on an assertion failure. No model endpoint outside loopback.
        restore() { full up -d --wait --wait-timeout 210 >&2; }
        trap restore EXIT
        full -f "$qa/capture.yaml" up -d --wait --wait-timeout 210 >&2
        stage
        if [[ "$action" == capture ]]; then run functional capture; else browser_check reminder; fi
        ;;
    recover)
        if [[ $# -gt 1 || ($# -eq 1 && "${1:-}" != --expanded) ]]; then
            echo 'Usage: recover [--expanded]' >&2
            exit 2
        fi
        full stop --timeout 45 >&2
        full up -d --wait --wait-timeout 210 >&2
        stage
        run functional recover "$@"
        ;;
    *) echo 'Actions: up-base, seed, semantic, walkthrough, expand, check-expansion, base, up, judge, compiled, patterns, recommendations, readings, burst, mixed, browser, reminder, capture, recover, vectors, status, stop, down' >&2; exit 1 ;;
esac
exit 0
}
