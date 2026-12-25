import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from dataclasses import dataclass
from http.cookiejar import CookieJar, DefaultCookiePolicy
from time import monotonic
from typing import Callable
from urllib.parse import urlsplit

import anyio
import httpx


_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_LOOPBACK = {"127.0.0.1", "::1"}
_RETRY_STATUS = {429, 502, 503, 504}
_MAX_REQUEST_BYTES = 4096
_MAX_RESPONSE_BYTES = 32768


def _number(name: str, default: int, low: int, high: int) -> int:
    value = int(os.getenv(f"STAFFOS_LLM_{name}", str(default)))
    if not low <= value <= high:
        raise ValueError
    return value


def _host_name(value: str) -> str:
    name = value.lower()
    if name in _LOOPBACK or (len(name) <= 253 and _HOST.fullmatch(name)):
        return name
    raise ValueError


@dataclass(frozen=True, repr=False)
class Policy:
    endpoint: httpx.URL
    host: str
    key: str
    model: str
    attempt_units: int
    task_units: int
    daily_units: int
    timeout: float
    retries: int
    max_tokens: int

    @classmethod
    def from_env(cls) -> tuple["Policy | None", str]:
        base, key, model = (os.getenv(f"STAFFOS_LLM_{name}", "").strip()
                            for name in ("BASE_URL", "API_KEY", "MODEL"))
        if not (base and key and model):
            return None, "not_configured"
        try:
            if any(ord(c) <= 32 or ord(c) == 127 or c in "\\?#" for c in base):
                return None, "invalid_endpoint"
            parsed = urlsplit(base)
            if not parsed.hostname or parsed.username is not None or "%" in parsed.netloc:
                return None, "invalid_endpoint"
            host = _host_name(parsed.hostname)
            endpoint = httpx.URL(f"{base.rstrip('/')}/chat/completions")
            if endpoint.host.strip("[]").lower() != host or not endpoint.netloc:
                return None, "invalid_endpoint"
            if parsed.scheme != "https" and not (parsed.scheme == "http" and host in _LOOPBACK
                                                  and os.getenv("STAFFOS_LLM_ALLOW_LOCAL_HTTP") == "1"):
                return None, "insecure_endpoint"
            allowed = {_host_name(h.strip()) for h in os.getenv("STAFFOS_LLM_ALLOWED_HOSTS", "").split(",") if h.strip()}
            if host not in allowed:
                return None, "host_not_allowed"
            if not key.isascii() or any(not 32 < ord(char) < 127 for char in key):
                return None, "invalid_config"
            model.encode("utf-8")
            return cls(endpoint, host, key, model, _number("ATTEMPT_COST_UNITS", 1, 1, 100000),
                       _number("TASK_MAX_UNITS", 2, 0, 100000), _number("EMPLOYEE_DAILY_UNITS", 20, 0, 100000),
                       _number("TIMEOUT_MS", 4000, 100, 5000) / 1000,
                       _number("MAX_RETRIES", 1, 0, 1), _number("MAX_TOKENS", 256, 1, 1024)), ""
        except (ValueError, httpx.InvalidURL):
            return None, "invalid_config"


@dataclass(frozen=True)
class Response:
    code: str
    data: dict | None = None
    status: int | None = None
    retry: bool = False


class ModelEgress:
    def __init__(self, client: httpx.AsyncClient, policy: Policy | None, blocked_reason: str):
        self.client, self.policy, self.blocked_reason = client, policy, blocked_reason

    def complete(self, messages: list[dict[str, str]], *, employee: str, task: str,
                 record: Callable[..., str | None]) -> dict | None:
        policy = self.policy
        ref = {"employee": employee, "task": task, "host": policy.host if policy else None}
        if not policy:
            if self.blocked_reason != "not_configured":
                record("llm_denied", **ref, attempt=0, cost_units=0, reason=self.blocked_reason)
            return None
        body = json.dumps({"model": policy.model, "messages": messages, "max_tokens": policy.max_tokens},
                          ensure_ascii=False, separators=(",", ":")).encode()
        if len(body) > _MAX_REQUEST_BYTES:
            record("llm_denied", **ref, attempt=0, cost_units=0, reason="request_too_large")
            return None
        deadline = monotonic() + policy.timeout
        for attempt in range(1, policy.retries + 2):
            reason = None
            if monotonic() >= deadline:
                reason = "deadline"
            elif attempt * policy.attempt_units > policy.task_units:
                reason = "task_budget"
            else:
                reason = record("llm_attempt", **ref, attempt=attempt, cost_units=policy.attempt_units,
                                daily_limit=policy.daily_units)
            if reason:
                record("llm_denied", **ref, attempt=attempt, cost_units=0, reason=reason)
                return None
            result = anyio.from_thread.run(self._request, policy, body, deadline - monotonic())
            usage = (result.data or {}).get("usage")
            tokens = ({field: usage[field] for field in ("prompt_tokens", "completion_tokens", "total_tokens")
                       if type(usage.get(field)) is int and usage[field] >= 0} if isinstance(usage, dict) else {})
            record("llm_result", **ref, attempt=attempt, cost_units=policy.attempt_units,
                   result=result.code, http_status=result.status, **tokens)
            if not result.retry:
                return result.data
        return None

    async def _request(self, policy: Policy, body: bytes, remaining: float) -> Response:
        if remaining <= 0:
            return Response("deadline")
        try:
            async with asyncio.timeout(min(remaining, 2.5)):
                async with self.client.stream("POST", policy.endpoint, content=body, headers={
                    "Authorization": f"Bearer {policy.key}", "Accept-Encoding": "identity",
                    "Content-Type": "application/json",
                }) as response:
                    status = response.status_code
                    if status != 200:
                        return Response("http_error", status=status, retry=status in _RETRY_STATUS)
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        return Response("invalid_response", status=status)
                    payload = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(payload) + len(chunk) > _MAX_RESPONSE_BYTES:
                            return Response("response_too_large", status=status)
                        payload.extend(chunk)
                    data = json.loads(payload)
                    return (Response("response_ok", data, status) if isinstance(data, dict)
                            else Response("invalid_response", status=status))
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return Response("connect_failed", retry=True)
        except httpx.PoolTimeout:
            return Response("pool_timeout")
        except httpx.TimeoutException:
            return Response("io_timeout")
        except TimeoutError:
            return Response("deadline")
        except (httpx.HTTPError, httpx.InvalidURL):
            return Response("transport_error")
        except (ValueError, RecursionError):
            return Response("invalid_response")


def _client() -> httpx.AsyncClient:
    # 共享连接只复用传输，不继承任何上游会话状态。
    cookies = CookieJar(policy=DefaultCookiePolicy(allowed_domains=()))
    return httpx.AsyncClient(limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
                             timeout=httpx.Timeout(connect=1.0, read=2.0, write=1.0, pool=0.25),
                             follow_redirects=False, trust_env=False, cookies=cookies)


@asynccontextmanager
async def lifespan(app):
    policy, reason = Policy.from_env()
    async with _client() as client:
        app.state.model_egress = ModelEgress(client, policy, reason)
        try:
            yield
        finally:
            del app.state.model_egress
