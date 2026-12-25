import asyncio
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
import app.main as m
from app import state_support


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "STATE", m.fresh_state())
    monkeypatch.setattr(m, "STATE_FILE", tmp_path / "state.json")
    for name in ("ALLOW_LOCAL_HTTP", "TIMEOUT_MS", "MAX_RETRIES", "MAX_TOKENS", "ATTEMPT_COST_UNITS",
                 "TASK_MAX_UNITS", "EMPLOYEE_DAILY_UNITS"):
        monkeypatch.delenv(f"STAFFOS_LLM_{name}", raising=False)
    for name, value in {"BASE_URL": "https://model.example/v1", "API_KEY": "test-key",
                        "MODEL": "test-model", "ALLOWED_HOSTS": "model.example"}.items():
        monkeypatch.setenv(f"STAFFOS_LLM_{name}", value)


def employee(client):
    emp = client.post("/api/employees", json={}).json()["id"]
    assert client.post(f"/api/employees/{emp}/exam").json()["correct"] == 20
    return emp


def task(client, emp):
    response = client.post("/api/tasks", json={"employee_id": emp, "message": "退货运费谁出？"})
    assert response.status_code == 200, response.json()
    return response.json()


def provider_response():
    policy = m.kb_search("退货运费谁出？")[0]
    return {"choices": [{"message": {"content": json.dumps({"citation_id": policy["id"], "quote": policy["body"]})}}],
            "usage": {"prompt_tokens": 110, "completion_tokens": 50, "total_tokens": 160,
                      "extra": "not-for-audit"}}


@pytest.mark.parametrize(("name", "value"), [
    ("ALLOWED_HOSTS", ""), ("ALLOWED_HOSTS", "example"), ("ALLOWED_HOSTS", "*.example"),
    ("BASE_URL", "https://model.example.other.example/v1"),
    ("BASE_URL", "https://user@model.example/v1"), ("BASE_URL", "https://model.example/v1?value=test"),
    ("BASE_URL", "https://model.example/v1#fragment"), ("BASE_URL", "http://model.example/v1"),
    ("BASE_URL", "http://127.0.0.1/v1"), ("MAX_RETRIES", "20"), ("TIMEOUT_MS", "5001"),
    ("MODEL", "a" * 5000),
])
def test_invalid_egress_zero_transport(monkeypatch, name, value):
    monkeypatch.setenv(f"STAFFOS_LLM_{name}", value)
    post = AsyncMock()
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    with TestClient(m.app) as client:
        emp = employee(client)
        result = task(client, emp)
        assert result["draft_source"] == "retrieval"
        events = client.get("/api/audit").json()["events"]
        denied = [e for e in events if e["event"] == "llm_denied"]
        assert len(denied) == 1 and denied[0]["task"] == result["id"]
        assert denied[0]["cost_units"] == 0
    post.assert_not_called()


def test_redirect_is_not_followed(monkeypatch):
    post = AsyncMock(return_value=httpx.Response(307, headers={"Location": "https://other.example/v1"}))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    with TestClient(m.app) as client:
        result = task(client, employee(client))
        assert result["draft_source"] == "retrieval"
    post.assert_awaited_once()


@pytest.mark.parametrize(("limit", "reason"), [("TASK_MAX_UNITS", "task_budget"),
                                               ("EMPLOYEE_DAILY_UNITS", "employee_budget")])
def test_retry_respects_both_cost_limits(monkeypatch, limit, reason):
    monkeypatch.setenv(f"STAFFOS_LLM_{limit}", "3")
    monkeypatch.setenv("STAFFOS_LLM_ATTEMPT_COST_UNITS", "2")
    if limit == "EMPLOYEE_DAILY_UNITS":
        monkeypatch.setenv("STAFFOS_LLM_TASK_MAX_UNITS", "4")
    post = AsyncMock(return_value=httpx.Response(503))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    with TestClient(m.app) as client:
        emp = employee(client)
        result = task(client, emp)
        events = [e for e in client.get("/api/audit").json()["events"] if e.get("task") == result["id"]]
        assert [(e["event"], e["attempt"], e["cost_units"]) for e in events if e["event"].startswith("llm_")] == [
            ("llm_attempt", 1, 2), ("llm_result", 1, 2), ("llm_denied", 2, 0),
        ]
        assert next(e for e in events if e["event"] == "llm_denied")["reason"] == reason
        bill = client.get("/api/billing").json()["rows"][0]
        assert (bill["credits"], bill["llm_cost_units"]) == (21, 2)
    post.assert_awaited_once()


def test_retry_is_capped_and_audit_is_minimal(monkeypatch):
    post = AsyncMock(side_effect=[httpx.ConnectTimeout("private-error"), httpx.Response(200, json=provider_response())])
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    with TestClient(m.app) as client:
        result = task(client, employee(client))
        assert result["draft_source"] == "llm"
        relevant = [row for row in client.get("/api/audit").json()["events"] if row["event"].startswith("llm_")]
        assert [row.get("result") for row in relevant if row["event"] == "llm_result"] == ["connect_failed", "response_ok"]
        assert relevant[-1]["total_tokens"] == 160
        assert all(row["host"] == "model.example" and row["task"] == result["id"] for row in relevant)
        audit = json.dumps(relevant, ensure_ascii=False)
        assert all(s not in audit for s in ("test-key", "private-error", "not-for-audit", "/v1", "退货运费"))
    assert post.await_count == 2


def test_two_transient_failures_do_not_make_third_attempt(monkeypatch):
    post = AsyncMock(return_value=httpx.Response(503))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    with TestClient(m.app) as client:
        assert task(client, employee(client))["draft_source"] == "retrieval"
    assert post.await_count == 2


def test_employee_last_unit_is_atomic_and_survives_reload(monkeypatch):
    monkeypatch.setenv("STAFFOS_LLM_EMPLOYEE_DAILY_UNITS", "1")

    async def check_reserved_before_send(request):
        disk = json.loads(m.STATE_FILE.read_text())
        assert sum(e["event"] == "llm_attempt" for e in disk["audit"]) == 1
        await asyncio.sleep(0.06)
        return httpx.Response(200, json=provider_response())

    post = AsyncMock(side_effect=check_reserved_before_send)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    with TestClient(m.app) as client:
        emp = employee(client)
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = [future.result() for future in [workers.submit(task, client, emp) for _ in range(2)]]
        assert sorted(t["draft_source"] for t in results) == ["llm", "retrieval"]
    monkeypatch.setattr(m, "STATE", m.load_state())
    with TestClient(m.app) as client:
        assert task(client, emp)["draft_source"] == "retrieval"
        assert client.get("/api/billing").json()["rows"][0]["llm_cost_units"] == 1
    post.assert_awaited_once()


def test_no_egress_if_reservation_cannot_be_saved(monkeypatch):
    original = state_support.write_snapshot

    def refuse_attempt(path, state):
        if state["audit"][-1]["event"] == "llm_attempt":
            raise OSError("private filesystem information")
        original(path, state)

    monkeypatch.setattr(state_support, "write_snapshot", refuse_attempt)
    post = AsyncMock()
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    with TestClient(m.app) as client:
        result = task(client, employee(client))
        rows = client.get("/api/audit").json()["events"]
        assert result["draft_source"] == "retrieval"
        assert not any(e["event"] == "llm_attempt" for e in rows)
        assert any(e.get("reason") == "audit_unavailable" for e in rows)
    post.assert_not_called()


def test_absolute_deadline_cancels_slow_stream(monkeypatch):
    class SlowStream(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            while True:
                await asyncio.sleep(0.01)
                yield b" "

        async def aclose(self):
            self.closed = True

    stream = SlowStream()
    post = AsyncMock(return_value=httpx.Response(200, stream=stream))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", post)
    monkeypatch.setenv("STAFFOS_LLM_TIMEOUT_MS", "120")
    with TestClient(m.app) as client:
        emp = employee(client)
        start = time.monotonic()
        assert task(client, emp)["draft_source"] == "retrieval"
        assert time.monotonic() - start < 1.0
        assert stream.closed
        assert any(e.get("result") == "deadline" for e in client.get("/api/audit").json()["events"])
    post.assert_awaited_once()


def test_loopback_pool_reuses_one_connection_without_cookies(monkeypatch):
    observed = []
    body = json.dumps(provider_response()).encode()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            observed.append((self.client_address[1], self.headers.get("Cookie")))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Set-Cookie", "upstream_session=test-value; Path=/")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            monkeypatch.setenv("STAFFOS_LLM_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
            monkeypatch.setenv("STAFFOS_LLM_ALLOWED_HOSTS", "127.0.0.1")
            monkeypatch.setenv("STAFFOS_LLM_ALLOW_LOCAL_HTTP", "1")
            monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
            monkeypatch.setenv("NO_PROXY", "")
            with TestClient(m.app) as client:
                pool = m.app.state.model_egress.client
                emp = employee(client)
                for _ in range(2):
                    assert task(client, emp)["draft_source"] == "llm"
            assert pool.is_closed
        finally:
            server.shutdown()
            thread.join()
    assert len(observed) == 2
    assert observed[0] == observed[1]
    assert observed[0][1] is None
