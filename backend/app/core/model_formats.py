"""StaffOS 模型全格式适配层（2026-12-28 雇主要求：支持所有模型格式）。

为什么：内核可换（自研/插件/cc-switch 式现成 Agent 内核）后，各供应商
请求/响应/流式/工具调用格式互不相同。借 LiteLLM/cc-switch 本地路由的
「统一中间格式」思路自研薄适配（不引入重依赖）：以 canonical 枢纽格式
为中心，任意格式经枢纽互转，不写 N×N 两两转换。

覆盖：OpenAI Chat / OpenAI Responses / Anthropic Messages / Gemini
Native / OpenRouter / Bedrock Converse / Ollama 本地 / OpenAI 兼容通用
+ 国内预设（DeepSeek/Qwen/GLM/Kimi/MiniMax）。

诚实边界：纯转换函数，不发网络请求、不真连供应商；预设状态只标
configured_unverified（env 已配未实连）/ planned，密钥只报 env 名
与是否已配，绝不回显值。出站治理仍走 llm_egress 既有链路。
"""
from __future__ import annotations

import json
import os
from typing import Any

from fastapi import APIRouter, Body, HTTPException

# ---------------------------------------------------------------- 注册表
FORMATS: dict[str, dict] = {
    "openai_chat": {"name": "OpenAI Chat Completions", "vendor": "OpenAI",
                    "endpoint": "/v1/chat/completions", "stream": "sse"},
    "openai_responses": {"name": "OpenAI Responses", "vendor": "OpenAI",
                         "endpoint": "/v1/responses", "stream": "sse"},
    "anthropic_messages": {"name": "Anthropic Messages", "vendor": "Anthropic",
                           "endpoint": "/v1/messages", "stream": "sse"},
    "gemini_native": {"name": "Gemini Native generateContent", "vendor": "Google",
                      "endpoint": "/v1beta/models/{model}:generateContent", "stream": "sse"},
    "openrouter": {"name": "OpenRouter", "vendor": "OpenRouter",
                   "endpoint": "/api/v1/chat/completions", "stream": "sse",
                   "notes": "OpenAI 兼容 + models 兜底/provider 路由/usage.include"},
    "bedrock_converse": {"name": "AWS Bedrock Converse", "vendor": "AWS",
                         "endpoint": "/model/{model}/converse", "stream": "eventstream"},
    "ollama": {"name": "Ollama / 本地", "vendor": "Ollama",
               "endpoint": "/api/chat", "stream": "ndjson"},
    "openai_compatible": {"name": "OpenAI 兼容通用", "vendor": "custom",
                          "endpoint": "/v1/chat/completions", "stream": "sse"},
}

# 供应商预设：只记 base_url 与 api_key_env 名；example_models 为示例·待确认
PROVIDERS: list[dict] = [
    {"id": "openai", "name": "OpenAI", "format": "openai_chat", "region": "intl",
     "base_url": "https://api.openai.com/v1", "api_key_env": "OPENAI_API_KEY"},
    {"id": "openai_responses", "name": "OpenAI Responses", "format": "openai_responses",
     "region": "intl", "base_url": "https://api.openai.com/v1", "api_key_env": "OPENAI_API_KEY"},
    {"id": "anthropic", "name": "Anthropic Claude", "format": "anthropic_messages",
     "region": "intl", "base_url": "https://api.anthropic.com", "api_key_env": "ANTHROPIC_API_KEY"},
    {"id": "gemini", "name": "Google Gemini", "format": "gemini_native", "region": "intl",
     "base_url": "https://generativelanguage.googleapis.com", "api_key_env": "GEMINI_API_KEY"},
    {"id": "openrouter", "name": "OpenRouter", "format": "openrouter", "region": "intl",
     "base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY"},
    {"id": "bedrock", "name": "AWS Bedrock", "format": "bedrock_converse", "region": "intl",
     "base_url": "", "api_key_env": "AWS_ACCESS_KEY_ID",
     "notes": "base_url 按 region 拼 bedrock-runtime 端点，签名走 AWS SigV4（不在本层）"},
    {"id": "ollama", "name": "Ollama 本地", "format": "ollama", "region": "local",
     "base_url": "http://127.0.0.1:11434", "api_key_env": ""},
    {"id": "deepseek", "name": "DeepSeek", "format": "openai_compatible", "region": "cn",
     "base_url": "https://api.deepseek.com/v1", "api_key_env": "DEEPSEEK_API_KEY",
     "quirks": ["reasoning_content 思考字段"]},
    {"id": "qwen", "name": "通义千问 Qwen（百炼兼容模式）", "format": "openai_compatible",
     "region": "cn", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
     "api_key_env": "DASHSCOPE_API_KEY", "quirks": ["extra_body.enable_thinking"]},
    {"id": "glm", "name": "智谱 GLM", "format": "openai_compatible", "region": "cn",
     "base_url": "https://open.bigmodel.cn/api/paas/v4", "api_key_env": "ZHIPU_API_KEY"},
    {"id": "kimi", "name": "Kimi（Moonshot）", "format": "openai_compatible", "region": "cn",
     "base_url": "https://api.moonshot.cn/v1", "api_key_env": "MOONSHOT_API_KEY"},
    {"id": "minimax", "name": "MiniMax", "format": "openai_compatible", "region": "cn",
     "base_url": "https://api.minimaxi.com/v1", "api_key_env": "MINIMAX_API_KEY"},
    {"id": "custom_openai_compatible", "name": "自定义 OpenAI 兼容", "format": "openai_compatible",
     "region": "custom", "base_url": "", "api_key_env": "STAFFOS_LLM_API_KEY"},
]

STOP_REASONS = ("end_turn", "tool_use", "max_tokens", "stop_sequence", "refusal", "error")


class FormatError(ValueError):
    """格式未知或载荷非法（API 层映射 400），不静默编造。"""


def _check(fmt: str) -> str:
    if fmt not in FORMATS:
        raise FormatError(f"未知模型格式: {fmt}，可选: {sorted(FORMATS)}")
    return fmt


def list_formats() -> list[dict]:
    return [{"id": k, **v} for k, v in FORMATS.items()]


def list_providers(env: dict | None = None) -> list[dict]:
    env = os.environ if env is None else env
    out = []
    for p in PROVIDERS:
        configured = bool(p["api_key_env"] and env.get(p["api_key_env"]))
        out.append({**p, "key_configured": configured,
                    "status": "configured_unverified" if configured else "planned"})
    return out


# ---------------------------------------------------------------- canonical 工具
def _blocks(content: Any) -> list[dict]:
    if content is None:
        return []
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    return [dict(b) for b in content if isinstance(b, dict)]


def _text(blocks: list[dict]) -> str:
    return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")


def _parse_args(v: Any) -> dict:
    if isinstance(v, dict):
        return v
    if isinstance(v, str) and v.strip():
        try:
            parsed = json.loads(v)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except json.JSONDecodeError:
            return {"_raw": v}
    return {}


def _dump_args(v: Any) -> str:
    return json.dumps(v if isinstance(v, dict) else {}, ensure_ascii=False)


def _tool_names_by_id(messages: list[dict]) -> dict[str, str]:
    names = {}
    for m in messages:
        for b in _blocks(m.get("content")):
            if b.get("type") == "tool_use" and b.get("id"):
                names[b["id"]] = b.get("name", "")
    return names


def _norm_request(req: dict) -> dict:
    if not isinstance(req, dict) or not isinstance(req.get("messages"), list):
        raise FormatError("canonical 请求须含 messages 列表")
    return {"model": req.get("model", ""), "system": req.get("system", ""),
            "messages": [{"role": m.get("role", "user"), "content": _blocks(m.get("content"))}
                         for m in req["messages"]],
            "tools": req.get("tools") or [], "tool_choice": req.get("tool_choice", "auto"),
            "temperature": req.get("temperature"), "max_tokens": req.get("max_tokens"),
            "stop": req.get("stop") or [], "stream": bool(req.get("stream")),
            "extra": req.get("extra") or {}}


def _choice_name(tc: Any) -> str | None:
    return tc.get("name") if isinstance(tc, dict) else None


# ---------------------------------------------------------------- 请求：canonical -> 各格式
def _req_openai_chat(r: dict, openrouter: bool = False) -> dict:
    msgs = ([{"role": "system", "content": r["system"]}] if r["system"] else [])
    for m in r["messages"]:
        blocks = m["content"]
        if m["role"] == "tool" or any(b["type"] == "tool_result" for b in blocks):
            for b in blocks:
                if b["type"] == "tool_result":
                    msgs.append({"role": "tool", "tool_call_id": b.get("tool_use_id", ""),
                                 "content": b.get("content", "") if isinstance(b.get("content"), str)
                                 else _text(_blocks(b.get("content")))})
            continue
        parts, calls = [], []
        for b in blocks:
            if b["type"] == "text":
                parts.append({"type": "text", "text": b["text"]})
            elif b["type"] == "image":
                url = b.get("url") or f"data:{b.get('media_type','image/png')};base64,{b.get('data','')}"
                parts.append({"type": "image_url", "image_url": {"url": url}})
            elif b["type"] == "tool_use":
                calls.append({"id": b.get("id", ""), "type": "function",
                              "function": {"name": b.get("name", ""),
                                           "arguments": _dump_args(b.get("input"))}})
        msg: dict[str, Any] = {"role": m["role"],
                               "content": parts[0]["text"] if len(parts) == 1
                               and parts[0]["type"] == "text" and not calls else parts}
        if calls:
            msg["tool_calls"] = calls
            if not parts:
                msg["content"] = None
        msgs.append(msg)
    out: dict[str, Any] = {"model": r["model"], "messages": msgs, "stream": r["stream"]}
    if r["tools"]:
        out["tools"] = [{"type": "function", "function": {
            "name": t["name"], "description": t.get("description", ""),
            "parameters": t.get("input_schema") or {"type": "object", "properties": {}}}}
            for t in r["tools"]]
        name = _choice_name(r["tool_choice"])
        out["tool_choice"] = ({"type": "function", "function": {"name": name}} if name
                              else r["tool_choice"] if r["tool_choice"] in ("auto", "none", "required")
                              else "auto")
    if r["temperature"] is not None:
        out["temperature"] = r["temperature"]
    if r["max_tokens"]:
        out["max_tokens"] = r["max_tokens"]
    if r["stop"]:
        out["stop"] = r["stop"]
    if openrouter:  # OpenRouter 专有：models 兜底/provider 路由/usage 统计
        for k in ("models", "provider", "transforms", "route", "reasoning"):
            if k in r["extra"]:
                out[k] = r["extra"][k]
        out.setdefault("usage", {"include": True})
    elif r["extra"]:
        out.update(r["extra"])
    return out


def _req_openai_responses(r: dict) -> dict:
    items = []
    for m in r["messages"]:
        for b in m["content"]:
            if b["type"] == "tool_use":
                items.append({"type": "function_call", "call_id": b.get("id", ""),
                              "name": b.get("name", ""), "arguments": _dump_args(b.get("input"))})
            elif b["type"] == "tool_result":
                items.append({"type": "function_call_output", "call_id": b.get("tool_use_id", ""),
                              "output": b.get("content", "") if isinstance(b.get("content"), str)
                              else _text(_blocks(b.get("content")))})
        text = _text(m["content"])
        if text:
            kind = "output_text" if m["role"] == "assistant" else "input_text"
            items.append({"role": m["role"], "content": [{"type": kind, "text": text}]})
    out: dict[str, Any] = {"model": r["model"], "input": items, "stream": r["stream"]}
    if r["system"]:
        out["instructions"] = r["system"]
    if r["tools"]:
        out["tools"] = [{"type": "function", "name": t["name"],
                         "description": t.get("description", ""),
                         "parameters": t.get("input_schema") or {"type": "object", "properties": {}}}
                        for t in r["tools"]]
        name = _choice_name(r["tool_choice"])
        out["tool_choice"] = ({"type": "function", "name": name} if name
                              else r["tool_choice"] if r["tool_choice"] in ("auto", "none", "required")
                              else "auto")
    if r["temperature"] is not None:
        out["temperature"] = r["temperature"]
    if r["max_tokens"]:
        out["max_output_tokens"] = r["max_tokens"]
    return out


def _req_anthropic(r: dict) -> dict:
    msgs = []
    for m in r["messages"]:
        blocks = []
        for b in m["content"]:
            if b["type"] == "text":
                blocks.append({"type": "text", "text": b["text"]})
            elif b["type"] == "thinking":
                blocks.append({"type": "thinking", "thinking": b.get("thinking", "")})
            elif b["type"] == "image":
                src = ({"type": "url", "url": b["url"]} if b.get("url") else
                       {"type": "base64", "media_type": b.get("media_type", "image/png"),
                        "data": b.get("data", "")})
                blocks.append({"type": "image", "source": src})
            elif b["type"] == "tool_use":
                blocks.append({"type": "tool_use", "id": b.get("id", ""),
                               "name": b.get("name", ""), "input": b.get("input") or {}})
            elif b["type"] == "tool_result":
                blocks.append({"type": "tool_result", "tool_use_id": b.get("tool_use_id", ""),
                               "content": b.get("content", ""),
                               **({"is_error": True} if b.get("is_error") else {})})
        msgs.append({"role": "assistant" if m["role"] == "assistant" else "user",
                     "content": blocks})
    out: dict[str, Any] = {"model": r["model"], "messages": msgs,
                           "max_tokens": r["max_tokens"] or 4096, "stream": r["stream"]}
    if r["system"]:
        out["system"] = r["system"]
    if r["tools"]:
        out["tools"] = [{"name": t["name"], "description": t.get("description", ""),
                         "input_schema": t.get("input_schema") or {"type": "object", "properties": {}}}
                        for t in r["tools"]]
        name = _choice_name(r["tool_choice"])
        out["tool_choice"] = ({"type": "tool", "name": name} if name else
                              {"type": {"auto": "auto", "required": "any", "none": "none"}
                               .get(r["tool_choice"], "auto")})
    if r["temperature"] is not None:
        out["temperature"] = r["temperature"]
    if r["stop"]:
        out["stop_sequences"] = r["stop"]
    return out


def _req_gemini(r: dict) -> dict:
    names = _tool_names_by_id(r["messages"])
    contents = []
    for m in r["messages"]:
        parts = []
        for b in m["content"]:
            if b["type"] == "text":
                parts.append({"text": b["text"]})
            elif b["type"] == "image" and b.get("data"):
                parts.append({"inline_data": {"mime_type": b.get("media_type", "image/png"),
                                              "data": b["data"]}})
            elif b["type"] == "tool_use":
                parts.append({"functionCall": {"name": b.get("name", ""),
                                               "args": b.get("input") or {}}})
            elif b["type"] == "tool_result":
                # Gemini 以函数名回填结果（无 tool_use_id 概念）
                fname = b.get("name") or names.get(b.get("tool_use_id", ""), "")
                content = b.get("content", "")
                parts.append({"functionResponse": {"name": fname, "response":
                             content if isinstance(content, dict) else {"result": content}}})
        contents.append({"role": "model" if m["role"] == "assistant" else "user", "parts": parts})
    out: dict[str, Any] = {"contents": contents}
    if r["system"]:
        out["systemInstruction"] = {"parts": [{"text": r["system"]}]}
    gen: dict[str, Any] = {}
    if r["temperature"] is not None:
        gen["temperature"] = r["temperature"]
    if r["max_tokens"]:
        gen["maxOutputTokens"] = r["max_tokens"]
    if r["stop"]:
        gen["stopSequences"] = r["stop"]
    if gen:
        out["generationConfig"] = gen
    if r["tools"]:
        out["tools"] = [{"functionDeclarations": [
            {"name": t["name"], "description": t.get("description", ""),
             "parameters": t.get("input_schema") or {"type": "object", "properties": {}}}
            for t in r["tools"]]}]
        name = _choice_name(r["tool_choice"])
        mode = "ANY" if (name or r["tool_choice"] == "required") else \
            "NONE" if r["tool_choice"] == "none" else "AUTO"
        cfg: dict[str, Any] = {"mode": mode}
        if name:
            cfg["allowedFunctionNames"] = [name]
        out["toolConfig"] = {"functionCallingConfig": cfg}
    return out


def _req_bedrock(r: dict) -> dict:
    msgs = []
    for m in r["messages"]:
        blocks = []
        for b in m["content"]:
            if b["type"] == "text":
                blocks.append({"text": b["text"]})
            elif b["type"] == "image" and b.get("data"):
                fmt = (b.get("media_type") or "image/png").split("/")[-1]
                blocks.append({"image": {"format": fmt, "source": {"bytes": b["data"]}}})
            elif b["type"] == "tool_use":
                blocks.append({"toolUse": {"toolUseId": b.get("id", ""),
                                           "name": b.get("name", ""), "input": b.get("input") or {}}})
            elif b["type"] == "tool_result":
                content = b.get("content", "")
                blocks.append({"toolResult": {"toolUseId": b.get("tool_use_id", ""),
                               "content": [{"text": content if isinstance(content, str)
                                            else _text(_blocks(content))}],
                               "status": "error" if b.get("is_error") else "success"}})
        msgs.append({"role": "assistant" if m["role"] == "assistant" else "user",
                     "content": blocks})
    out: dict[str, Any] = {"modelId": r["model"], "messages": msgs}
    if r["system"]:
        out["system"] = [{"text": r["system"]}]
    inf: dict[str, Any] = {}
    if r["max_tokens"]:
        inf["maxTokens"] = r["max_tokens"]
    if r["temperature"] is not None:
        inf["temperature"] = r["temperature"]
    if r["stop"]:
        inf["stopSequences"] = r["stop"]
    if inf:
        out["inferenceConfig"] = inf
    if r["tools"]:
        name = _choice_name(r["tool_choice"])
        choice = ({"tool": {"name": name}} if name else
                  {"any": {}} if r["tool_choice"] == "required" else {"auto": {}})
        out["toolConfig"] = {"tools": [{"toolSpec": {
            "name": t["name"], "description": t.get("description", ""),
            "inputSchema": {"json": t.get("input_schema") or {"type": "object", "properties": {}}}}}
            for t in r["tools"]], "toolChoice": choice}
    return out


def _req_ollama(r: dict) -> dict:
    msgs = ([{"role": "system", "content": r["system"]}] if r["system"] else [])
    for m in r["messages"]:
        msg: dict[str, Any] = {"role": m["role"], "content": _text(m["content"])}
        images = [b["data"] for b in m["content"] if b["type"] == "image" and b.get("data")]
        if images:
            msg["images"] = images
        calls = [{"function": {"name": b.get("name", ""), "arguments": b.get("input") or {}}}
                 for b in m["content"] if b["type"] == "tool_use"]  # Ollama 参数为 dict
        if calls:
            msg["tool_calls"] = calls
        for b in m["content"]:
            if b["type"] == "tool_result":
                msgs.append({"role": "tool", "content": b.get("content", "")
                             if isinstance(b.get("content"), str) else _text(_blocks(b.get("content")))})
        if msg["content"] or calls or images:
            msgs.append(msg)
    out: dict[str, Any] = {"model": r["model"], "messages": msgs, "stream": r["stream"]}
    if r["tools"]:
        out["tools"] = [{"type": "function", "function": {
            "name": t["name"], "description": t.get("description", ""),
            "parameters": t.get("input_schema") or {"type": "object", "properties": {}}}}
            for t in r["tools"]]
    opts: dict[str, Any] = {}
    if r["temperature"] is not None:
        opts["temperature"] = r["temperature"]
    if r["max_tokens"]:
        opts["num_predict"] = r["max_tokens"]
    if r["stop"]:
        opts["stop"] = r["stop"]
    if opts:
        out["options"] = opts
    return out


_REQ_BUILDERS = {
    "openai_chat": lambda r: _req_openai_chat(r),
    "openai_compatible": lambda r: _req_openai_chat(r),
    "openrouter": lambda r: _req_openai_chat(r, openrouter=True),
    "openai_responses": _req_openai_responses,
    "anthropic_messages": _req_anthropic,
    "gemini_native": _req_gemini,
    "bedrock_converse": _req_bedrock,
    "ollama": _req_ollama,
}


def to_provider_request(fmt: str, canonical: dict) -> dict:
    return _REQ_BUILDERS[_check(fmt)](_norm_request(canonical))


# ---------------------------------------------------------------- 跨格式转换 + API
def convert_request(from_fmt: str, to_fmt: str, payload: dict) -> dict:
    """任意格式请求 -> 任意格式请求（经 canonical 枢纽）。"""
    from app.core.model_formats_parse import parse_request
    _check(from_fmt); _check(to_fmt)
    canonical = parse_request(from_fmt, payload)
    return {"from": from_fmt, "to": to_fmt, "canonical": canonical,
            "payload": to_provider_request(to_fmt, canonical)}


def convert_response(from_fmt: str, to_fmt: str, payload: dict) -> dict:
    """任意格式响应 -> 任意格式响应（经 canonical 枢纽）。"""
    from app.core.model_formats_parse import build_response, parse_response
    _check(from_fmt); _check(to_fmt)
    canonical = parse_response(from_fmt, payload)
    return {"from": from_fmt, "to": to_fmt, "canonical": canonical,
            "payload": build_response(to_fmt, canonical)}


def normalize_response(fmt: str, payload: dict) -> dict:
    from app.core.model_formats_parse import parse_response
    return parse_response(_check(fmt), payload)


router = APIRouter(prefix="/api/model-formats", tags=["model-formats"])


def _guard(fn):
    try:
        return fn()
    except FormatError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("")
def formats_list() -> dict:
    return {"formats": list_formats(), "providers": list_providers(),
            "note": "纯格式转换层，不真连供应商；configured_unverified=env 已配未实连"}


@router.get("/{format_id}")
def format_detail(format_id: str) -> dict:
    return _guard(lambda: {"id": _check(format_id), **FORMATS[format_id],
                           "providers": [p for p in list_providers()
                                         if p["format"] == format_id]})


@router.post("/convert/request")
def api_convert_request(body: dict = Body(...)) -> dict:
    return _guard(lambda: convert_request(body.get("from", ""), body.get("to", ""),
                                          body.get("payload") or {}))


@router.post("/convert/response")
def api_convert_response(body: dict = Body(...)) -> dict:
    return _guard(lambda: convert_response(body.get("from", ""), body.get("to", ""),
                                           body.get("payload") or {}))


@router.post("/normalize/response")
def api_normalize_response(body: dict = Body(...)) -> dict:
    return _guard(lambda: normalize_response(body.get("format", ""), body.get("payload") or {}))


@router.post("/stream/normalize")
def api_stream_normalize(body: dict = Body(...)) -> dict:
    from app.core.model_formats_stream import normalize_stream
    return _guard(lambda: {"format": body.get("format", ""),
                           "events": normalize_stream(body.get("format", ""),
                                                      body.get("events") or [])})
