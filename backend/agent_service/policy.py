"""The only raw model context allowed is an explicitly selected loopback developer endpoint."""
from dataclasses import dataclass, field

from rag.adapters import config, validate_url
from utils.contract_api import ContractError, request_fingerprint


def unavailable():
    return ContractError("AGENT_DEPENDENCY_NOT_READY", "生成服务未启用或配置无效，可继续练习并查看规则建议", 503, retryable=True)


@dataclass(frozen=True)
class Endpoint:
    scope: str
    url: str = field(repr=False)
    key: str = field(repr=False)
    model: str
    mode: str
    daily: int
    parallel: int
    timeout: int

    @property
    def external(self):
        return self.scope != "local"


def endpoint():
    scope = config("AGENT_MODEL_SCOPE", "external")
    url, model = config("AGENT_MODEL_URL"), config("AGENT_MODEL_NAME")
    key = config("AGENT_MODEL_API_KEY", "")
    mode = config("AGENT_MODEL_MODE", "tools")
    try:
        parts = validate_url(url)
        if (not model or not model.strip() or len(model) > 100 or mode not in ("tools", "json_schema")
                or parts.query or "@" in parts.netloc or "\\" in url or "%" in parts.netloc or not parts.netloc.isascii()):
            raise ValueError()
        loopback = parts.hostname in ("127.0.0.1", "::1")
        if scope == "local" and loopback:
            return Endpoint(scope, url, key, model, mode, 0, 0, 30)
        # Capture runs exercise the full external policy with a synthetic key and a local HTTP sink.
        if not ((scope == "external" and parts.scheme == "https") or (scope == "capture" and loopback)):
            raise ValueError()
        daily = int(config("AGENT_DAILY_CALL_LIMIT", 0))
        parallel = int(config("AGENT_MAX_CONCURRENT", 1))
        timeout = int(config("AGENT_TIMEOUT_SECONDS", 15))
        if not key.strip() or not key.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in key):
            raise ValueError()
        if daily <= 0 or not 1 <= parallel <= 32 or not 1 <= timeout <= 30:
            raise ValueError()
        return Endpoint(scope, url, key, model, mode, daily, parallel, timeout)
    except (AttributeError, ValueError, TypeError, OverflowError):
        raise unavailable() from None


def available():
    try:
        endpoint()
        return True
    except ContractError:
        return False


def route(service):
    if service in ("submission_feedback", "code_explanation") and config("AGENT_MODEL_SCOPE", "external") != "local":
        return "rules"
    return config("AGENT_MODEL_SCOPE", "external")


def version(service):
    # A queued request cannot silently cross a policy boundary after a deployment.
    return request_fingerprint({"policy": "aggregate-v1", "route": route(service),
                                "endpoint": config("AGENT_MODEL_URL"), "model": config("AGENT_MODEL_NAME"),
                                "mode": config("AGENT_MODEL_MODE", "tools"), "version": config("AGENT_MODEL_CONFIG_VERSION", "v1")})


def verify_route(run):
    if run.input_payload.get("_policy_version") != version(run.service_type) or run.provider != route(run.service_type):
        raise ContractError("AGENT_DEPENDENCY_NOT_READY", "模型或隐私设置已变化，请重新发起请求", 409)


def think_seconds():
    wait = int(config("AGENT_THINK_SECONDS", 180))
    return max(0 if config("AGENT_MODEL_SCOPE", "external") in ("capture", "local") else 180, wait)
