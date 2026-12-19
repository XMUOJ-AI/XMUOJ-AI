"""Small supervisor entry point for independently recoverable durable workflows."""
import logging
import time

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

logger = logging.getLogger(__name__)


PASSES = {
    "judge": ("dispatch_judge_tasks", (), {}),
    "learning": ("recover_learning", (), {"backfill": True, "limit": 1000}),
    "agent": ("dispatch_agent_runs", (), {}),
    "import": ("recover_problem_imports", (), {}),
    "credentials": ("cleanup_user_credentials", (), {}),
    "vectors": ("rag_vectors", ("purge",), {}),
}


class Command(BaseCommand):
    help = "Run one workflow recovery pass, or poll under a process supervisor."

    def add_arguments(self, parser):
        parser.add_argument("workflow", choices=(*PASSES, "compact"))
        parser.add_argument("--interval", type=int, default=0)

    def handle(self, *args, **options):
        interval = options["interval"]
        if interval != 0 and interval < 10:
            raise CommandError("interval must be zero (one pass) or at least 10 seconds")
        names = list(PASSES) if options["workflow"] == "compact" else [options["workflow"]]
        while True:
            failed = False
            for name in names:
                command, args, kwargs = PASSES[name]
                close_old_connections()
                try:
                    call_command(command, *args, **kwargs)
                except Exception as exc:
                    failed = True
                    logger.error("workflow_recovery_failed workflow=%s type=%s", name, type(exc).__name__)
                finally:
                    close_old_connections()
            if not interval:
                if failed:
                    raise CommandError("Workflow recovery failed; retry when dependencies are available")
                return
            time.sleep(interval)
