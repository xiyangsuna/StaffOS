"""模型全格式适配：注册表/预设诚实状态/请求转换/响应归一/流式归一/API。"""
import sys

import pytest

sys.path.insert(0, "backend")

from fastapi.testclient import TestClient

from app.core.model_formats import (FORMATS, FormatError, convert_request,
                                    convert_response, list_providers,
                                    normalize_response, to_provider_request)
from app.core.model_formats_stream import normalize_stream
from app.main import app

c = TestClient(app)

CANONICAL = {
    "model": "m-x", "system": "你是客服", "temperature": 0.2, "max_tokens": 512,
    "messages": [
        {"role": "user", "content": "查订单 A1"},
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": "tu1", "name": "order_lookup", "input": {"id": "A1"}}]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "tu1", "content": "已发货"}]},
    ],
    "tools": [{"name": "order_lookup", "description": "查订单",
               "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}}}],
    "tool_choice": "required",
}


def test_registry_and_provider_presets_honest_status():
    assert {"openai_chat", "openai_responses", "anthropic_messages", "gemini_native",
            "openrouter", "bedrock_converse", "ollama", "openai_compatible"} <= set(FORMATS)
    providers = {p["id"]: p for p in list_providers({})}
    assert {"openai", "anthropic", "gemini", "openrouter", "bedrock", "ollama",
            "deepseek", "qwen", "glm", "kimi", "minimax"} <= set(providers)
    assert all(p["status"] == "planned" for p in providers.values())  # 未配不冒充已连
    configured = {p["id"]: p for p in list_providers({"OPENROUTER_API_KEY": "sk-secret"})}
    assert configured["openrouter"]["status"] == "configured_unverified"
    assert "sk-secret" not in str(configured)  # 密钥不回显


def test_request_builders_all_formats_tool_conversion():
    chat = to_provider_request("openai_chat", CANONICAL)
    assert chat["messages"][0] == {"role": "system", "content": "你是客服"}
    assert chat["messages"][2]["tool_calls"][0]["function"]["arguments"] == '{"id": "A1"}'
    assert chat["messages"][3] == {"role": "tool", "tool_call_id": "tu1", "content": "已发货"}
    assert chat["tool_choice"] == "required" and chat["tools"][0]["type"] == "function"

    resp = to_provider_request("openai_responses", CANONICAL)
    assert resp["instructions"] == "你是客服" and resp["max_output_tokens"] == 512
    kinds = [i.get("type") for i in resp["input"]]
    assert "function_call" in kinds and "function_call_output" in kinds
    assert resp["tools"][0]["name"] == "order_lookup"

    anth = to_provider_request("anthropic_messages", CANONICAL)
    assert anth["system"] == "你是客服" and anth["tool_choice"] == {"type": "any"}
    assert anth["messages"][1]["content"][0]["type"] == "tool_use"

    gem = to_provider_request("gemini_native", CANONICAL)
    assert gem["systemInstruction"]["parts"][0]["text"] == "你是客服"
    fn_resp = gem["contents"][2]["parts"][0]["functionResponse"]
    assert fn_resp["name"] == "order_lookup"  # 由历史 tool_use 回填函数名
    assert gem["toolConfig"]["functionCallingConfig"]["mode"] == "ANY"

    bed = to_provider_request("bedrock_converse", CANONICAL)
    assert bed["system"] == [{"text": "你是客服"}]
    assert bed["messages"][1]["content"][0]["toolUse"]["toolUseId"] == "tu1"
    assert bed["toolConfig"]["toolChoice"] == {"any": {}}
    assert bed["inferenceConfig"]["maxTokens"] == 512

    oll = to_provider_request("ollama", CANONICAL)
    assert oll["options"] == {"temperature": 0.2, "num_predict": 512}
    call = [m for m in oll["messages"] if m.get("tool_calls")][0]["tool_calls"][0]
    assert call["function"]["arguments"] == {"id": "A1"}  # Ollama 参数为 dict

    orr = to_provider_request("openrouter", {**CANONICAL, "extra": {
        "models": ["a/b", "c/d"], "provider": {"order": ["OpenAI"], "allow_fallbacks": True}}})
    assert orr["models"] == ["a/b", "c/d"] and orr["usage"] == {"include": True}
    assert orr["provider"]["allow_fallbacks"] is True


def test_cross_format_request_conversion():
    anthropic_req = {"model": "claude-x", "system": "你是客服", "max_tokens": 1024,
                     "messages": CANONICAL["messages"],
                     "tools": CANONICAL["tools"], "tool_choice": {"type": "tool", "name": "order_lookup"}}
    out = convert_request("anthropic_messages", "openai_chat", anthropic_req)
    assert out["canonical"]["tool_choice"] == {"name": "order_lookup"}
    assert out["payload"]["tool_choice"] == {"type": "function",
                                             "function": {"name": "order_lookup"}}
    back = convert_request("openai_chat", "anthropic_messages", out["payload"])
    assert back["payload"]["system"] == "你是客服"
    assert back["payload"]["messages"][1]["content"][0]["name"] == "order_lookup"
    with pytest.raises(FormatError):
        convert_request("nope", "openai_chat", {})


def test_response_normalization_all_formats():
    chat = normalize_response("openai_chat", {
        "id": "1", "model": "gpt-x", "choices": [{"finish_reason": "tool_calls", "message": {
            "content": None, "reasoning_content": "想一想",
            "tool_calls": [{"id": "c1", "function": {"name": "order_lookup",
                                                     "arguments": '{"id":"A9"}'}}]}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5,
                  "prompt_tokens_details": {"cached_tokens": 4}}})
    assert chat["stop_reason"] == "tool_use" and chat["usage"]["cache_read"] == 4
    assert chat["content"][0] == {"type": "thinking", "thinking": "想一想"}
    assert chat["content"][1]["input"] == {"id": "A9"}

    anth = normalize_response("anthropic_messages", {
        "id": "2", "model": "claude-x", "stop_reason": "max_tokens",
        "content": [{"type": "text", "text": "部分"}], "usage": {"input_tokens": 3, "output_tokens": 9}})
    assert anth["stop_reason"] == "max_tokens" and anth["usage"]["output_tokens"] == 9

    gem = normalize_response("gemini_native", {
        "modelVersion": "gemini-x", "candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"functionCall": {"name": "order_lookup", "args": {"id": "A3"}}}]}}],
        "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 2}})
    assert gem["stop_reason"] == "tool_use"
    assert gem["content"][0]["synthesized_id"] is True  # Gemini 无 id，合成并标注

    bed = normalize_response("bedrock_converse", {
        "stopReason": "tool_use", "output": {"message": {"content": [
            {"toolUse": {"toolUseId": "t9", "name": "order_lookup", "input": {"id": "A4"}}}]}},
        "usage": {"inputTokens": 6, "outputTokens": 3}})
    assert bed["content"][0]["id"] == "t9" and bed["usage"]["input_tokens"] == 6

    oll = normalize_response("ollama", {
        "model": "qwen-local", "done_reason": "stop",
        "message": {"content": "好", "tool_calls": [
            {"function": {"name": "order_lookup", "arguments": {"id": "A5"}}}]},
        "prompt_eval_count": 8, "eval_count": 4})
    assert oll["stop_reason"] == "tool_use" and oll["usage"]["output_tokens"] == 4

    resp = normalize_response("openai_responses", {
        "id": "3", "model": "gpt-x", "status": "completed",
        "output": [{"type": "message", "content": [{"type": "output_text", "text": "已发货"}]}],
        "usage": {"input_tokens": 11, "output_tokens": 6}})
    assert resp["stop_reason"] == "end_turn" and resp["content"][0]["text"] == "已发货"

    orr = normalize_response("openrouter", {
        "id": "4", "model": "a/b", "choices": [{"finish_reason": "stop",
                                                 "message": {"content": "好"}}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "cost": 0.001}})
    assert orr["usage"]["cost"] == 0.001

    conv = convert_response("anthropic_messages", "gemini_native", {
        "id": "5", "model": "claude-x", "stop_reason": "tool_use",
        "content": [{"type": "tool_use", "id": "tu7", "name": "order_lookup", "input": {"id": "A7"}}],
        "usage": {"input_tokens": 1, "output_tokens": 2}})
    part = conv["payload"]["candidates"][0]["content"]["parts"][0]
    assert part["functionCall"] == {"name": "order_lookup", "args": {"id": "A7"}}


def test_stream_normalization():
    anth = normalize_stream("anthropic_messages", [
        {"type": "message_start", "message": {"model": "claude-x", "usage": {"input_tokens": 10}}},
        {"type": "content_block_start", "index": 0,
         "content_block": {"type": "tool_use", "id": "tu2", "name": "order_lookup"}},
        {"type": "content_block_delta", "index": 0,
         "delta": {"type": "input_json_delta", "partial_json": '{"id":'}},
        {"type": "content_block_delta", "index": 0,
         "delta": {"type": "input_json_delta", "partial_json": '"A2"}'}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 7}},
        {"type": "message_stop"}])
    types = [e["type"] for e in anth]
    assert types[0] == "message_start" and types[-1] == "message_stop"
    end = [e for e in anth if e["type"] == "tool_use_end"][0]
    assert end["input"] == {"id": "A2"}  # 增量拼回完整参数

    chat = normalize_stream("openai_chat", [
        {"model": "gpt-x", "choices": [{"delta": {"content": "你"}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1",
                     "function": {"name": "order_lookup", "arguments": '{"id":'}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0,
                     "function": {"arguments": '"A1"}'}}]}, "finish_reason": "tool_calls"}],
         "usage": {"prompt_tokens": 9, "completion_tokens": 4}}])
    assert [e["type"] for e in chat][:2] == ["message_start", "text_delta"]
    assert [e for e in chat if e["type"] == "tool_use_end"][0]["input"] == {"id": "A1"}
    assert chat[-2]["stop_reason"] == "tool_use"

    gem = normalize_stream("gemini_native", [
        {"candidates": [{"content": {"parts": [{"text": "已"}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "发货"}]}, "finishReason": "STOP"}],
         "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 3}}])
    assert "".join(e.get("text", "") for e in gem if e["type"] == "text_delta") == "已发货"

    bed = normalize_stream("bedrock_converse", [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": "好"}}},
        {"messageStop": {"stopReason": "end_turn"}}])
    assert [e["type"] for e in bed] == ["message_start", "text_delta",
                                        "message_delta", "message_stop"]

    oll = normalize_stream("ollama", [
        {"model": "qwen-local", "message": {"content": "你"}, "done": False},
        {"message": {"content": "好"}, "done": True, "done_reason": "stop",
         "prompt_eval_count": 3, "eval_count": 2}])
    assert oll[-1]["type"] == "message_stop" and oll[-2]["usage"]["output_tokens"] == 2

    resp = normalize_stream("openai_responses", [
        {"type": "response.created", "response": {"model": "gpt-x"}},
        {"type": "response.output_text.delta", "delta": "好"},
        {"type": "response.completed", "response": {"usage": {"input_tokens": 4, "output_tokens": 1}}}])
    assert [e["type"] for e in resp] == ["message_start", "text_delta",
                                         "message_delta", "message_stop"]


def test_api_endpoints():
    r = c.get("/api/model-formats")
    assert r.status_code == 200
    ids = {f["id"] for f in r.json()["formats"]}
    assert "openrouter" in ids and "anthropic_messages" in ids
    assert c.get("/api/model-formats/openrouter").status_code == 200
    assert c.get("/api/model-formats/nope").status_code == 400
    r = c.post("/api/model-formats/convert/request", json={
        "from": "anthropic_messages", "to": "openai_chat",
        "payload": {"model": "claude-x", "system": "s", "max_tokens": 10,
                    "messages": [{"role": "user", "content": "hi"}]}})
    assert r.status_code == 200
    assert r.json()["payload"]["messages"][0]["role"] == "system"
    r = c.post("/api/model-formats/stream/normalize", json={
        "format": "ollama", "events": [{"message": {"content": "好"}, "done": True}]})
    assert r.status_code == 200 and r.json()["events"][-1]["type"] == "message_stop"
    r = c.post("/api/model-formats/convert/response", json={
        "from": "nope", "to": "openai_chat", "payload": {}})
    assert r.status_code == 400
