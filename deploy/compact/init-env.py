"""Generate once, never print secrets or overwrite an existing deployment."""
import argparse
import os
from pathlib import Path
from secrets import token_hex

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("path", type=Path)
parser.add_argument("--disposable", action="store_true", help="Use the explicit database and account names required by synthetic acceptance tools.")
args = parser.parse_args()
config = {"COMPOSE_PROJECT_NAME": "xmuoj" + ("-qa" if args.disposable else ""),
          "OJ_DATABASE": "xmuoj_disposable" if args.disposable else "xmuoj",
          "OJ_DB_ROOT": token_hex(32), "OJ_DB_PASSWORD": token_hex(32), "OJ_JUDGE_TOKEN": token_hex(32),
          "OJ_ADMIN_NAME": "smoke_root" if args.disposable else "oj_admin", "OJ_ADMIN_PASSWORD": token_hex(14),
          "OJ_HTTPS_PORT": "18443", "OJ_IMAGE": "xmuoj-ai:compact", "OJ_ENCODER": "xmuoj-bge:compact",
          "OJ_PROVIDER_URL": "", "OJ_PROVIDER_NAME": "", "OJ_PROVIDER_KEY": "", "OJ_PROVIDER_LIMIT": "0", "OJ_PROVIDER_PARALLEL": "1",
          "OJ_PROVIDER_TIMEOUT": "15", "OJ_PROVIDER_VERSION": "v1", "OJ_PROVIDER_MODE": "tools"}
with os.fdopen(os.open(args.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as handle:
    for name, value in config.items():
        handle.write(f"{name}={value}\n")
