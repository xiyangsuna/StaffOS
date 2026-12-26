import json
import sys
import threading

import pytest

sys.path.insert(0, "backend")
from app.open_api import (ApiKeyStore, OpenApiClient, OpenApiError,
                          TemplateReviewQueue, WebhookHub, sign_webhook,
                          verify_webhook)

SPEC = {"name": "第三方客服", "desc": "接待咨询、查订单、草拟回复",
        "category": "客服", "tools": ["kb_search", "order_lookup"],
        "data_scope": "本店知识库与订单（只读）", "daily_budget": 50,
        "approval_mode": "per_item"}


class Clock:
    def __init__(self, start=1_700_000_000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


# --------------------------------------------------------------- API Key

def test_issue_returns_plaintext_once_and_stores_only_hash():
    store = ApiKeyStore(now_fn=Clock())
    issued = store.issue("alice", "生产", ["templates:read", "tasks:read"])
    plain = issued["api_key"]
    assert plain.startswith("sos_live_")
    view = issued["key"]
    assert "secret" not in json.dumps(view) and "hash" not in json.dumps(view)
    assert plain not in json.dumps(store.list_keys("alice"))
    assert plain not in json.dumps(store.audit)  # 审计不落明文
    key = store.authenticate(plain, "templates:read")
    assert key.owner == "alice" and key.last_used_at is not None


def test_issue_validates_scopes_and_limits():
    store = ApiKeyStore(now_fn=Clock())
    with pytest.raises(OpenApiError, match="unknown_scope"):
        store.issue("alice", "x", ["admin:all"])
    with pytest.raises(OpenApiError, match="scope_required"):
        store.issue("alice", "x", [])
    with pytest.raises(OpenApiError, match="rate_limit_invalid"):
        store.issue("alice", "x", ["tasks:read"], rate_limit=0)
    with pytest.raises(OpenApiError, match="owner_required"):
        store.issue("", "x", ["tasks:read"])


def test_authenticate_rejects_bad_expired_revoked_and_wrong_scope():
    clock = Clock()
    store = ApiKeyStore(now_fn=clock)
    plain = store.issue("alice", "x", ["tasks:read"],
                        ttl_seconds=100)["api_key"]
    with pytest.raises(OpenApiError, match="api_key_malformed"):
        store.authenticate("not-a-key")
    with pytest.raises(OpenApiError, match="api_key_invalid"):
        store.authenticate(plain[:-3] + "zzz")
    with pytest.raises(OpenApiError, match="scope_denied"):
        store.authenticate(plain, "employees:hire")
    clock.advance(101)
    with pytest.raises(OpenApiError, match="api_key_expired"):
        store.authenticate(plain)
    plain2 = store.issue("alice", "y", ["tasks:read"])["api_key"]
    key_id = store.list_keys("alice")[1]["id"]
    with pytest.raises(OpenApiError, match="api_key_not_found"):
        store.revoke(key_id, "mallory")  # 跨户撤销同码拒绝
    store.revoke(key_id, "alice")
    store.revoke(key_id, "alice")  # 幂等
    with pytest.raises(OpenApiError, match="api_key_revoked"):
        store.authenticate(plain2)


def test_rate_limit_sliding_window_with_retry_after():
    clock = Clock()
    store = ApiKeyStore(now_fn=clock)
    plain = store.issue("alice", "x", ["tasks:read"],
                        rate_limit=3, rate_window=60)["api_key"]
    for _ in range(3):
        store.consume(plain, "tasks:read")
    with pytest.raises(OpenApiError) as exc:
        store.consume(plain, "tasks:read")
    assert exc.value.reason == "rate_limited"
    assert 0 < exc.value.retry_after <= 60
    clock.advance(30)
    with pytest.raises(OpenApiError, match="rate_limited"):
        store.consume(plain)  # 窗口未滑出仍限流
    clock.advance(31)
    key = store.consume(plain)  # 窗口滑出后恢复
    assert key.request_count == 4


def test_rate_limit_is_per_key_and_concurrent_exact():
    store = ApiKeyStore(now_fn=Clock())
    plain = store.issue("alice", "x", ["tasks:read"],
                        rate_limit=50, rate_window=60)["api_key"]
    other = store.issue("bob", "y", ["tasks:read"],
                        rate_limit=1, rate_window=60)["api_key"]
    errors = []

    def hit():
        try:
            store.consume(plain)
        except OpenApiError as exc:  # pragma: no cover - 失败时才走
            errors.append(exc)

    threads = [threading.Thread(target=hit) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    with pytest.raises(OpenApiError, match="rate_limited"):
        store.consume(plain)  # 第 51 次超限
    store.consume(other)  # 其他 Key 不受影响


# ----------------------------------------------------------- 模板审核队列

def test_review_queue_rejects_never_granted_before_queueing():
    queue = TemplateReviewQueue(now_fn=Clock())
    with pytest.raises(OpenApiError, match="template_invalid.*永不授权"):
        queue.submit("alice", {**SPEC, "tools": ["kb_search", "refund_execute"]})
    assert queue.queue() == [] and queue.stats()["total"] == 0


def test_review_queue_fifo_claim_decide_flow():
    clock = Clock()
    queue = TemplateReviewQueue(now_fn=clock)
    first = queue.submit("alice", dict(SPEC))
    clock.advance(10)
    second = queue.submit("bob", {**SPEC, "name": "销售助手",
                                  "category": "销售",
                                  "tools": ["crm_read", "reminder_create"],
                                  "data_scope": "本团队 CRM（只读）"})
    assert [i["id"] for i in queue.queue()] == [first.id, second.id]
    assert queue.queue()[0]["waiting_seconds"] == 10
    claimed = queue.claim_next("reviewer")
    assert claimed.id == first.id and claimed.status == "in_review"
    with pytest.raises(OpenApiError, match="reviewer_mismatch"):
        queue.decide(first.id, "other-reviewer", approve=True)
    with pytest.raises(OpenApiError, match="reject_note_required"):
        queue.decide(first.id, "reviewer", approve=False)
    queue.decide(first.id, "reviewer", approve=False, note="描述太简略")
    assert first.status == "rejected" and first.note == "描述太简略"
    with pytest.raises(OpenApiError, match="review_not_claimed"):
        queue.decide(first.id, "reviewer", approve=True)  # 裁决后不可改
    claimed2 = queue.claim_next("reviewer")
    clock.advance(20)
    queue.decide(claimed2.id, "reviewer", approve=True)
    assert second.status == "approved" and queue.queue() == []
    stats = queue.stats()
    assert stats["by_status"]["approved"] == 1
    assert stats["by_status"]["rejected"] == 1
    assert stats["avg_decision_seconds"] == 15  # (10 + 20) / 2


def test_review_queue_skips_own_submission_no_self_review():
    queue = TemplateReviewQueue(now_fn=Clock())
    mine = queue.submit("alice", dict(SPEC))
    assert queue.claim_next("alice") is None  # 自己提交的领不到
    theirs = queue.submit("bob", {**SPEC, "name": "运营助手",
                                  "category": "运营",
                                  "tools": ["ops_data_read", "draft_write"],
                                  "data_scope": "经营数据（只读）"})
    claimed = queue.claim_next("alice")
    assert claimed.id == theirs.id  # 跳过自己的，领下一条
    assert queue.get(mine.id).status == "pending"


# ---------------------------------------------------------------- Webhook

def test_webhook_sign_and_verify_with_replay_window():
    body = b'{"event":"task.delivered"}'
    signature = sign_webhook("whsec_test", body, 1_700_000_000)
    assert signature.startswith("t=1700000000,v1=")
    assert verify_webhook("whsec_test", body, signature, now=1_700_000_100)
    assert not verify_webhook("whsec_wrong", body, signature,
                              now=1_700_000_100)
    assert not verify_webhook("whsec_test", body + b"x", signature,
                              now=1_700_000_100)  # 篡改 body
    assert not verify_webhook("whsec_test", body, signature,
                              now=1_700_000_000 + 301)  # 超防重放窗口
    assert not verify_webhook("whsec_test", body, "garbage",
                              now=1_700_000_100)


def test_webhook_register_validates_url_and_events():
    hub = WebhookHub(transport=lambda *a: 200, now_fn=Clock())
    with pytest.raises(OpenApiError, match="webhook_url_must_be_https"):
        hub.register("alice", "http://example.com/hook", ["task.delivered"])
    with pytest.raises(OpenApiError, match="unknown_event"):
        hub.register("alice", "https://example.com/hook", ["nope"])
    ok = hub.register("alice", "http://localhost:9000/hook",
                      ["task.delivered"])  # localhost 开发例外
    assert ok["secret"].startswith("whsec_")
    assert "secret" not in json.dumps(ok["endpoint"])


def test_webhook_emit_delivers_signed_payload_only_to_subscribers():
    clock = Clock()
    seen = []

    def transport(url, body, headers):
        seen.append((url, body, headers))
        return 200

    hub = WebhookHub(transport=transport, now_fn=clock)
    reg = hub.register("alice", "https://example.com/hook",
                       ["task.delivered"])
    hub.register("alice", "https://example.com/other", ["billing.settled"])
    hub.register("bob", "https://example.com/bob", ["task.delivered"])
    results = hub.emit("alice", "task.delivered", {"task_id": "t-1"})
    assert len(results) == 1 and results[0]["status"] == "delivered"
    url, body, headers = seen[0]
    assert url == "https://example.com/hook"
    assert json.loads(body)["data"] == {"task_id": "t-1"}
    assert verify_webhook(reg["secret"], body,
                          headers["X-StaffOS-Signature"], now=clock.now)
    with pytest.raises(OpenApiError, match="unknown_event"):
        hub.emit("alice", "nope", {})


def test_webhook_retry_backoff_then_success_and_dead_letter():
    clock = Clock()
    calls = {"n": 0}

    def flaky(url, body, headers):
        calls["n"] += 1
        return 500 if calls["n"] < 3 else 200

    hub = WebhookHub(transport=flaky, now_fn=clock, backoff_base=30)
    hub.register("alice", "https://example.com/hook", ["task.delivered"])
    first = hub.emit("alice", "task.delivered", {})[0]
    assert first["status"] == "pending" and first["attempts"] == 1
    assert first["next_retry_at"] == clock.now + 30  # 退避 30s
    assert hub.process_due() == []  # 未到期不重试
    clock.advance(30)
    second = hub.process_due()[0]
    assert second["attempts"] == 2
    assert second["next_retry_at"] == clock.now + 60  # 退避翻倍
    clock.advance(60)
    third = hub.process_due()[0]
    assert third["status"] == "delivered" and third["attempts"] == 3

    def always_fail(url, body, headers):
        raise ConnectionError("down")

    hub2 = WebhookHub(transport=always_fail, now_fn=clock,
                      max_attempts=3, backoff_base=1)
    hub2.register("alice", "https://example.com/hook", ["task.delivered"])
    hub2.emit("alice", "task.delivered", {})
    for _ in range(3):
        clock.advance(10)
        hub2.process_due()
    dead = hub2.deliveries(status="dead")
    assert len(dead) == 1 and dead[0]["attempts"] == 3
    assert "ConnectionError" in dead[0]["last_error"]
    assert hub2.stats()["dead"] == 1


def test_webhook_disabled_endpoint_stops_delivery():
    hub = WebhookHub(transport=lambda *a: 200, now_fn=Clock())
    reg = hub.register("alice", "https://example.com/hook",
                       ["task.delivered"])
    with pytest.raises(OpenApiError, match="webhook_not_found"):
        hub.disable(reg["endpoint"]["id"], "mallory")
    hub.disable(reg["endpoint"]["id"], "alice")
    assert hub.emit("alice", "task.delivered", {}) == []
    assert hub.stats()["active_endpoints"] == 0


# ------------------------------------------------------------------- SDK

def test_sdk_client_headers_and_error_mapping():
    seen = {}

    def transport(method, url, headers, body):
        seen.update(method=method, url=url, headers=headers, body=body)
        return 200, {"templates": []}

    client = OpenApiClient("sos_live_x_y", transport=transport)
    assert client.list_templates() == {"templates": []}
    assert seen["headers"]["Authorization"] == "Bearer sos_live_x_y"
    assert seen["url"].endswith("/v2/templates")

    limited = OpenApiClient(
        "k", transport=lambda *a: (429, {"retry_after": 12}))
    with pytest.raises(OpenApiError) as exc:
        limited.dispatch_task("emp-1", "hi")
    assert exc.value.reason == "rate_limited" and exc.value.retry_after == 12

    denied = OpenApiClient(
        "k", transport=lambda *a: (403, {"reason": "scope_denied:tasks:dispatch"}))
    with pytest.raises(OpenApiError, match="scope_denied"):
        denied.dispatch_task("emp-1", "hi")

    unconfigured = OpenApiClient("k")
    with pytest.raises(OpenApiError, match="transport_not_configured"):
        unconfigured.list_templates()  # 未配置不假装成功
