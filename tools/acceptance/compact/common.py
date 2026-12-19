"""Test harness for the dedicated, empty Compose stack, never a school or development instance."""
import os
from pathlib import Path
from secrets import token_hex
import time
from uuid import uuid4

import django
import requests

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "oj.settings")
django.setup()
from account.models import User, UserProfile
from django.conf import settings

BASE = "https://127.0.0.1:1443"
HERE = Path(__file__).parent
if (not __debug__ or os.getenv("XMUOJ_ACCEPTANCE") != "compact" or settings.DATABASES["default"]["NAME"] != "xmuoj_disposable"
        or not User.objects.filter(username="smoke_root").exists()):
    raise SystemExit("Run only against synthetic compact acceptance data")


def api(client, endpoint, body=None, *, key=None, **params):
    headers = {"Referer": BASE + "/", "X-CSRFToken": client.cookies.get("csrftoken", "")}
    if key or endpoint in ("recommendation/refresh", "agent/v1/runs"):
        headers["Idempotency-Key"] = key or str(uuid4())
    response = client.request("GET" if body is None else "POST", BASE+"/api/"+endpoint, params=params, json=body,
                              headers=headers, allow_redirects=False, timeout=20)
    assert 200 <= response.status_code < 300, (endpoint, response.status_code)
    result = response.json()
    assert result.get("error") is None, (endpoint, result.get("error"))
    return result["data"]


def session(name, password):
    client = requests.Session()
    client.trust_env = False
    client.verify = "/data/ssl/server.crt"
    client.get(BASE+"/api/profile", timeout=10)
    assert client.cookies.get("csrftoken")
    api(client, "login", {"username": name, "password": password})
    return client


def student(prefix):
    password = token_hex(10)
    user = User(username=prefix + "_" + token_hex(5))
    user.set_password(password)
    user.save()
    UserProfile.objects.create(user=user)
    return user, session(user.username, password)


def wait(predicate, label, seconds=60, step=.15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        result = predicate()
        if result:
            return result
        time.sleep(step)
    raise TimeoutError(label)
