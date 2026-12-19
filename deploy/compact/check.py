"""Run inside the compact backend. Readiness checks never submit code or contact a provider."""
import argparse
import json
import os
import socket
import sys

import django
import redis
import requests


def encoder_ready(model, version):
    # Only the fixed, private Compose health route is queried. No search text, embedding or generation.
    if os.getenv("RAG_QUERY_ENCODER") != "http://encoder:8080/v1/embeddings":
        return False
    try:
        with requests.Session() as client:
            client.trust_env = False
            response = client.get("http://encoder:8080/health", timeout=3, allow_redirects=False)
            return response.status_code == 200 and response.json() == {"model": model, "version": version}
    except (requests.RequestException, ValueError):
        return False


def inspect_site(options, report):
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "oj.settings")
    django.setup()
    from django.conf import settings
    from django.db import connection, transaction
    from django.db.migrations.executor import MigrationExecutor
    from django.db.models import Exists, OuterRef
    from agent_service import policy
    from conf.models import JudgeServer
    from deploy.health_check import check_health
    from learning.eligibility import judgeable, visible_mappings
    from problem.models import Problem
    from rag import vectors

    socket.setdefaulttimeout(4)
    checks = report["checks"]
    checks["web_and_workers"] = check_health() is None
    checks["production_settings"] = not settings.DEBUG
    try:
        with redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=3, socket_timeout=3) as cache:
            checks["redis"] = bool(cache.ping())
    except redis.RedisError:
        checks["redis"] = False
    scope = os.getenv("AGENT_MODEL_SCOPE", "external")
    enabled = policy.available()
    report["generation"] = "configured" if enabled else "disabled"
    checks["external_scope"] = scope == "external"
    checks["code_stays_local"] = all(policy.route(s) == "rules" for s in ("code_explanation", "submission_feedback"))
    checks["generation_policy"] = (enabled and options.generation == "configured") or (
        not enabled and options.generation == "disabled" and os.getenv("AGENT_DAILY_CALL_LIMIT", "0") == "0")
    if os.getenv("DJANGO_SUPERUSER_PASSWORD"):
        report["warnings"].append("bootstrap_password_in_environment")
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cursor.execute("SELECT NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole FROM pg_roles WHERE rolname = current_user")
            checks["restricted_database_role"] = cursor.fetchone() == (True,)
        executor = MigrationExecutor(connection)
        checks["migrations"] = not executor.migration_plan(executor.loader.graph.leaf_nodes())
        if not checks["migrations"]:
            return
        healthy = sum(server.status == "normal" for server in JudgeServer.objects.filter(is_disabled=False))
        report["active_judges"] = healthy
        if options.practice:
            checks["judge_heartbeat"] = healthy > 0
            mapping = visible_mappings().filter(problem_id=OuterRef("pk"))
            problems = Problem.objects.filter(visible=True, contest__isnull=True).annotate(mapped=Exists(mapping))
            fields = ("languages", "spj", "spj_compile_ok", "spj_code", "spj_version", "spj_language", "test_case_score", "test_case_id")
            count = usable = mapped = 0
            for problem in problems.only(*fields).iterator(chunk_size=100):
                count += 1
                if judgeable(problem):
                    usable += 1
                    mapped += int(problem.mapped)
            report["practice"] = {"visible": count, "files_valid": usable, "mapped_and_eligible": mapped}
            checks["recommendable_problems"] = mapped > 0
            if usable < count:
                report["warnings"].append("some_problems_missing_language_or_tests")
            if mapped < usable:
                report["warnings"].append("some_problems_missing_mapping")
        if options.semantic:
            checks["pgvector"] = os.getenv("RAG_RETRIEVAL_BACKEND") == "pgvector" and vectors.ready()
            candidates = vectors.permitted()
            eligible = candidates.count()
            indexed = vectors.current(candidates).extra(where=["embedding IS NOT NULL"]).count() if checks["pgvector"] else 0
            report["readings"] = {"eligible_chunks": eligible, "current_vectors": indexed}
            checks["index_complete"] = eligible > 0 and indexed == eligible
    if options.semantic:
        checks["encoder"] = encoder_ready(vectors.MODEL, vectors.VERSION)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--practice", action="store_true", help="Require a judge heartbeat and a mapped, usable problem")
    parser.add_argument("--semantic", action="store_true", help="Check local encoder and coverage of visible, bound chunks")
    parser.add_argument("--generation", choices=("disabled", "configured"), default="disabled")
    options = parser.parse_args()
    report = {"checks": {}, "warnings": []}
    try:
        inspect_site(options, report)
    except Exception as exc:
        # Never serialize connection strings, stack traces, query parameters or paths on failure.
        report["error"] = type(exc).__name__
    success = "error" not in report and all(report["checks"].values())
    print(json.dumps({**report, "ok": success}, indent=2))
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
