import json
import os
import sys
from contextlib import nullcontext

from django.core.management.base import BaseCommand, CommandError
from rag import vectors


def rows(stream):
    while line := stream.readline(65537):
        if len(line) > 65536:
            raise ValueError()
        yield json.loads(line)


class Command(BaseCommand):
    help = "Prepare pgvector, export eligible changes, load offline embeddings or purge revoked vectors."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=("enable", "export", "load", "purge"))
        parser.add_argument("--file", default="-", help="Private JSONL file or - for standard input/output")

    def handle(self, *args, **options):
        action, path = options["action"], options["file"]
        try:
            if action == "enable":
                if not vectors.ready(install=True):
                    raise CommandError("Database operator must install the optional vector extension first.")
                self.stdout.write("pgvector ready")
            elif action == "purge":
                self.stdout.write(f"Removed {vectors.purge()} stale vectors")
            elif action == "export":
                dest = nullcontext(self.stdout) if path == "-" else os.fdopen(os.open(path, os.O_EXCL | os.O_WRONLY | os.O_CREAT, 0o600), "w", encoding="utf8")
                with dest as output:
                    for row in vectors.changes():
                        output.write(json.dumps(row, ensure_ascii=False) + "\n")
            else:
                src = nullcontext(sys.stdin) if path == "-" else open(path, encoding="utf8")
                with src as handle:
                    changed = vectors.install(rows(handle))
                self.stdout.write(f"Loaded {changed} vectors")
        except (ValueError, TypeError, AttributeError, OverflowError, RecursionError, OSError) as exc:
            raise CommandError(f"Cannot process vector manifest ({type(exc).__name__}). Check permissions, versions and current sources.") from None
