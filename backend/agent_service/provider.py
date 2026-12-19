"""Chat-completions transport. Build the external request here, never from arbitrary messages."""
import time
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rag.adapters import post_json
from utils.contract_api import ContractError, transaction_lock
from . import anonymous, policy
from .models import ProviderAttempt


@transaction.atomic
def reserve(run, endpoint):
    if endpoint.external:
        # Serialize admission, not I/O. Every actual attempt consumes quota even if the response was lost.
        transaction_lock("agent-provider", "all")
        now = timezone.now()
        attempts = ProviderAttempt.objects.filter(external=True)
        attempts.filter(status="started", started_time__lt=now - timedelta(seconds=60)).update(status="unknown", finished_time=now)
        day = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
        if attempts.filter(started_time__gte=day).count() >= endpoint.daily:
            raise ContractError("AGENT_BUDGET_EXCEEDED", "今日生成额度已用完，请使用规则建议", 429)
        if attempts.filter(status="started").count() >= endpoint.parallel:
            raise ContractError("AGENT_RATE_LIMITED", "生成服务正在处理其他请求，请稍后主动重试", 429, retryable=True)
    return ProviderAttempt.objects.create(run=run, external=endpoint.external)


def timeout():
    return ContractError("AGENT_PROVIDER_TIMEOUT", "模型运行超时", 504, retryable=True)


def request(run, deadline, *, local=None, path=None, topic=None):
    policy.verify_route(run)
    endpoint = policy.endpoint()
    if run.provider != endpoint.scope or endpoint.external != (local is None):
        raise policy.unavailable()
    if endpoint.external:
        messages, schema = anonymous.build(run, path, topic)
        tools = []
    else:
        messages, tools, schema = local
    payload = {"model": endpoint.model, "messages": messages, "response_format": {"type": "json_object"},
               "max_tokens": 2000, "temperature": 0.2}
    if schema is not None and endpoint.mode == "json_schema":
        payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "tutor_response", "schema": schema}}
    elif tools:
        payload.update(tools=tools, tool_choice="auto")
    if time.monotonic() >= deadline:
        raise timeout()
    attempt = reserve(run, endpoint)
    try:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            attempt.status = "expired"
            raise timeout()
        # No automatic POST retries. A failed or ambiguous response needs another explicit student request.
        attempt.status = "failed"
        limit = min(endpoint.timeout, remaining)
        started = time.monotonic()
        try:
            response = post_json(endpoint.url, payload, token=endpoint.key, timeout=limit, attempts=1)
        except ContractError:
            if time.monotonic() - started >= limit:
                raise timeout() from None
            raise ContractError("AGENT_PROVIDER_UNAVAILABLE", "模型供应商暂时不可用", 503, retryable=True) from None
        attempt.status = "invalid"
        try:
            usage = response.get("usage") or {}
            counts = {name: usage.get(name) for name in ("prompt_tokens", "completion_tokens")}
            if any(x is not None and (type(x) is not int or not 0 <= x <= 100000000) for x in counts.values()):
                raise ValueError()
            attempt.input_tokens, attempt.output_tokens = counts["prompt_tokens"], counts["completion_tokens"]
            choice = response["choices"][0]
            message = choice["message"]
            if not isinstance(message, dict) or choice.get("finish_reason") == "length" or (attempt.output_tokens or 0) > 2000:
                raise ValueError()
        except (AttributeError, KeyError, IndexError, TypeError, ValueError):
            raise ContractError("AGENT_OUTPUT_SCHEMA_INVALID", "模型响应不符合协议", 422, retryable=True) from None
        attempt.status = "received"
        return message, {key: value or 0 for key, value in counts.items()}, schema
    finally:
        attempt.finished_time = timezone.now()
        attempt.save(update_fields=["status", "finished_time", "input_tokens", "output_tokens"])


def complete(messages, tools, deadline, run, *, schema=None):
    message, usage, _ = request(run, deadline, local=(messages, tools, schema))
    return message, usage
