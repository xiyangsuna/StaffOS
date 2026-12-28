"""模型格式解析侧：各格式请求/响应 -> canonical，canonical 响应 -> 各格式。

与 model_formats.py（注册表+canonical+请求构建）配套拆分，守单文件
600 行规则。纯函数，不发网络请求；未知/非法载荷显式 FormatError。
"""
from __future__ import annotations

from typing import Any

from app.core.model_formats import FormatError, _blocks, _parse_args, _text

_FINISH = {"stop": "end_turn", "tool_calls": "tool_use", "function_call": "tool_use",
           "length": "max_tokens", "content_filter": "refusal",
           "STOP": "end_turn", "MAX_TOKENS": "max_tokens", "SAFETY": "refusal",
           "RECITATION": "refusal", "end_turn": "end_turn", "tool_use": "tool_use",
           "max_tokens": "max_tokens", "stop_sequence": "stop_sequence",
           "refusal": "refusal", "guardrail_intervened": "refusal",
           "content_filtered": "refusal"}


def _usage(inp=0, out=0, **kw) -> dict:
    return {"input_tokens": inp or 0, "output_tokens": out or 0,
            **{k: v for k, v in kw.items() if v}}


def _resp(rid, model, stop, blocks, usage, fmt) -> dict:
    return {"id": rid or "", "model": model or "", "role": "assistant",
            "stop_reason": _FINISH.get(stop or "", "end_turn"), "content": blocks,
            "usage": usage, "source_format": fmt}


# ---------------------------------------------------------------- 请求解析
def _openai_content(content: Any) -> list[dict]:
    if isinstance(content, str):
        return _blocks(content)
    blocks = []
    for p in content or []:
        if p.get("type") in ("text", "input_text", "output_text"):
            blocks.append({"type": "text", "text": p.get("text", "")})
        elif p.get("type") in ("image_url", "input_image"):
            url = (p.get("image_url") or {}).get("url") or p.get("image_url") or ""
            blocks.append({"type": "image", "url": url})
    return blocks


def _tools_openai(tools: list | None) -> list[dict]:
    return [{"name": (t.get("function") or t).get("name", ""),
             "description": (t.get("function") or t).get("description", ""),
             "input_schema": (t.get("function") or t).get("parameters") or {}}
            for t in tools or []]


def _choice_openai(tc: Any) -> Any:
    if isinstance(tc, dict):
        return {"name": (tc.get("function") or tc).get("name", "")}
    return tc if tc in ("auto", "none", "required") else "auto"


def parse_request(fmt: str, p: dict) -> dict:
    if not isinstance(p, dict):
        raise FormatError("请求载荷须为对象")
    base = {"model": p.get("model") or p.get("modelId") or "", "system": "",
            "messages": [], "tools": [], "tool_choice": "auto", "temperature": None,
            "max_tokens": None, "stop": [], "stream": bool(p.get("stream")), "extra": {}}
    if fmt in ("openai_chat", "openai_compatible", "openrouter"):
        for m in p.get("messages") or []:
            if m.get("role") == "system":
                base["system"] = m.get("content") or ""
            elif m.get("role") == "tool":
                base["messages"].append({"role": "user", "content": [{
                    "type": "tool_result", "tool_use_id": m.get("tool_call_id", ""),
                    "content": m.get("content", "")}]})
            else:
                blocks = _openai_content(m.get("content"))
                if m.get("reasoning_content"):
                    blocks.insert(0, {"type": "thinking", "thinking": m["reasoning_content"]})
                for c in m.get("tool_calls") or []:
                    fn = c.get("function") or {}
                    blocks.append({"type": "tool_use", "id": c.get("id", ""),
                                   "name": fn.get("name", ""), "input": _parse_args(fn.get("arguments"))})
                base["messages"].append({"role": m.get("role", "user"), "content": blocks})
        base.update(tools=_tools_openai(p.get("tools")), tool_choice=_choice_openai(p.get("tool_choice")),
                    temperature=p.get("temperature"),
                    max_tokens=p.get("max_tokens") or p.get("max_completion_tokens"),
                    stop=p.get("stop") or [])
        if fmt == "openrouter":
            base["extra"] = {k: p[k] for k in ("models", "provider", "transforms", "route", "reasoning") if k in p}
    elif fmt == "openai_responses":
        base["system"] = p.get("instructions") or ""
        items = p.get("input")
        if isinstance(items, str):
            base["messages"] = [{"role": "user", "content": _blocks(items)}]
        for it in items or [] if isinstance(items, list) else []:
            if it.get("type") == "function_call":
                base["messages"].append({"role": "assistant", "content": [{
                    "type": "tool_use", "id": it.get("call_id", ""), "name": it.get("name", ""),
                    "input": _parse_args(it.get("arguments"))}]})
            elif it.get("type") == "function_call_output":
                base["messages"].append({"role": "user", "content": [{
                    "type": "tool_result", "tool_use_id": it.get("call_id", ""),
                    "content": it.get("output", "")}]})
            elif it.get("role"):
                base["messages"].append({"role": it["role"],
                                         "content": _openai_content(it.get("content"))})
        base.update(tools=_tools_openai(p.get("tools")), tool_choice=_choice_openai(p.get("tool_choice")),
                    temperature=p.get("temperature"), max_tokens=p.get("max_output_tokens"))
    elif fmt == "anthropic_messages":
        sys_ = p.get("system")
        base["system"] = sys_ if isinstance(sys_, str) else _text(_blocks(sys_))
        for m in p.get("messages") or []:
            blocks = []
            for b in _blocks(m.get("content")):
                if b["type"] == "image":
                    src = b.get("source") or {}
                    blocks.append({"type": "image", "url": src.get("url", ""),
                                   "data": src.get("data", ""), "media_type": src.get("media_type", "")})
                elif b["type"] == "thinking":
                    blocks.append({"type": "thinking", "thinking": b.get("thinking", "")})
                else:
                    blocks.append(b)
            base["messages"].append({"role": m.get("role", "user"), "content": blocks})
        tc = p.get("tool_choice") or {}
        base.update(tools=[{"name": t["name"], "description": t.get("description", ""),
                            "input_schema": t.get("input_schema") or {}} for t in p.get("tools") or []],
                    tool_choice={"name": tc["name"]} if tc.get("type") == "tool" else
                    {"auto": "auto", "any": "required", "none": "none"}.get(tc.get("type"), "auto"),
                    temperature=p.get("temperature"), max_tokens=p.get("max_tokens"),
                    stop=p.get("stop_sequences") or [])
    elif fmt == "gemini_native":
        base["system"] = _text([{"type": "text", "text": q.get("text", "")}
                                for q in (p.get("systemInstruction") or {}).get("parts") or []])
        for i, c in enumerate(p.get("contents") or []):
            blocks = []
            for j, part in enumerate(c.get("parts") or []):
                if "text" in part:
                    blocks.append({"type": "thinking" if part.get("thought") else "text",
                                   **({"thinking": part["text"]} if part.get("thought")
                                      else {"text": part["text"]})})
                elif "functionCall" in part:
                    fc = part["functionCall"]
                    blocks.append({"type": "tool_use", "id": f"call_{fc.get('name','')}_{i}_{j}",
                                   "name": fc.get("name", ""), "input": fc.get("args") or {},
                                   "synthesized_id": True})  # Gemini 无调用 id，合成并标注
                elif "functionResponse" in part:
                    fr = part["functionResponse"]
                    blocks.append({"type": "tool_result", "tool_use_id": "",
                                   "name": fr.get("name", ""), "content": fr.get("response")})
                elif "inline_data" in part or "inlineData" in part:
                    d = part.get("inline_data") or part.get("inlineData") or {}
                    blocks.append({"type": "image", "data": d.get("data", ""),
                                   "media_type": d.get("mime_type") or d.get("mimeType", "")})
            base["messages"].append({"role": "assistant" if c.get("role") == "model" else "user",
                                     "content": blocks})
        gen = p.get("generationConfig") or {}
        decls = [d for t in p.get("tools") or [] for d in t.get("functionDeclarations") or []]
        cfg = (p.get("toolConfig") or {}).get("functionCallingConfig") or {}
        allowed = cfg.get("allowedFunctionNames") or []
        base.update(tools=[{"name": d["name"], "description": d.get("description", ""),
                            "input_schema": d.get("parameters") or {}} for d in decls],
                    tool_choice={"name": allowed[0]} if allowed else
                    {"ANY": "required", "NONE": "none"}.get(cfg.get("mode"), "auto"),
                    temperature=gen.get("temperature"), max_tokens=gen.get("maxOutputTokens"),
                    stop=gen.get("stopSequences") or [])
    elif fmt == "bedrock_converse":
        base["system"] = "".join(s.get("text", "") for s in p.get("system") or [])
        for m in p.get("messages") or []:
            base["messages"].append({"role": m.get("role", "user"),
                                     "content": _bedrock_blocks(m.get("content"))})
        inf = p.get("inferenceConfig") or {}
        tc = (p.get("toolConfig") or {}).get("toolChoice") or {}
        base.update(tools=[{"name": t["toolSpec"]["name"],
                            "description": t["toolSpec"].get("description", ""),
                            "input_schema": (t["toolSpec"].get("inputSchema") or {}).get("json") or {}}
                           for t in (p.get("toolConfig") or {}).get("tools") or []],
                    tool_choice={"name": tc["tool"]["name"]} if "tool" in tc else
                    "required" if "any" in tc else "auto",
                    temperature=inf.get("temperature"), max_tokens=inf.get("maxTokens"),
                    stop=inf.get("stopSequences") or [])
    elif fmt == "ollama":
        for m in p.get("messages") or []:
            if m.get("role") == "system":
                base["system"] = m.get("content") or ""
                continue
            blocks = _blocks(m.get("content"))
            blocks += [{"type": "image", "data": img} for img in m.get("images") or []]
            for c in m.get("tool_calls") or []:
                fn = c.get("function") or {}
                blocks.append({"type": "tool_use", "id": c.get("id", f"call_{fn.get('name','')}"),
                               "name": fn.get("name", ""), "input": _parse_args(fn.get("arguments")),
                               **({} if c.get("id") else {"synthesized_id": True})})
            if m.get("role") == "tool":
                blocks = [{"type": "tool_result", "tool_use_id": "", "content": m.get("content", "")}]
                base["messages"].append({"role": "user", "content": blocks})
            else:
                base["messages"].append({"role": m.get("role", "user"), "content": blocks})
        opts = p.get("options") or {}
        base.update(tools=_tools_openai(p.get("tools")), temperature=opts.get("temperature"),
                    max_tokens=opts.get("num_predict"), stop=opts.get("stop") or [])
    else:
        raise FormatError(f"未知模型格式: {fmt}")
    return base


def _bedrock_blocks(content: Any) -> list[dict]:
    blocks = []
    for b in content or []:
        if "text" in b:
            blocks.append({"type": "text", "text": b["text"]})
        elif "reasoningContent" in b:
            blocks.append({"type": "thinking",
                           "thinking": (b["reasoningContent"].get("reasoningText") or {}).get("text", "")})
        elif "toolUse" in b:
            tu = b["toolUse"]
            blocks.append({"type": "tool_use", "id": tu.get("toolUseId", ""),
                           "name": tu.get("name", ""), "input": tu.get("input") or {}})
        elif "toolResult" in b:
            tr = b["toolResult"]
            blocks.append({"type": "tool_result", "tool_use_id": tr.get("toolUseId", ""),
                           "content": "".join(c.get("text", "") for c in tr.get("content") or []),
                           "is_error": tr.get("status") == "error"})
        elif "image" in b:
            img = b["image"]
            blocks.append({"type": "image", "data": (img.get("source") or {}).get("bytes", ""),
                           "media_type": f"image/{img.get('format', 'png')}"})
    return blocks


# ---------------------------------------------------------------- 响应解析
def parse_response(fmt: str, p: dict) -> dict:
    if not isinstance(p, dict):
        raise FormatError("响应载荷须为对象")
    if fmt in ("openai_chat", "openai_compatible", "openrouter"):
        ch = (p.get("choices") or [{}])[0]
        msg = ch.get("message") or {}
        blocks = []
        thinking = msg.get("reasoning_content") or msg.get("reasoning")
        if thinking:
            blocks.append({"type": "thinking", "thinking": thinking})
        blocks += _openai_content(msg.get("content"))
        for c in msg.get("tool_calls") or []:
            fn = c.get("function") or {}
            blocks.append({"type": "tool_use", "id": c.get("id", ""), "name": fn.get("name", ""),
                           "input": _parse_args(fn.get("arguments"))})
        u = p.get("usage") or {}
        return _resp(p.get("id"), p.get("model"), ch.get("finish_reason"), blocks,
                     _usage(u.get("prompt_tokens"), u.get("completion_tokens"),
                            cache_read=(u.get("prompt_tokens_details") or {}).get("cached_tokens"),
                            cost=u.get("cost")), fmt)
    if fmt == "openai_responses":
        blocks = []
        for it in p.get("output") or []:
            if it.get("type") == "message":
                blocks += _openai_content(it.get("content"))
            elif it.get("type") == "function_call":
                blocks.append({"type": "tool_use", "id": it.get("call_id", ""),
                               "name": it.get("name", ""), "input": _parse_args(it.get("arguments"))})
            elif it.get("type") == "reasoning":
                txt = "".join(s.get("text", "") for s in it.get("summary") or [])
                if txt:
                    blocks.append({"type": "thinking", "thinking": txt})
        stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else \
            "max_tokens" if (p.get("incomplete_details") or {}).get("reason") == "max_output_tokens" \
            else "end_turn"
        u = p.get("usage") or {}
        return _resp(p.get("id"), p.get("model"), stop, blocks,
                     _usage(u.get("input_tokens"), u.get("output_tokens"),
                            cache_read=(u.get("input_tokens_details") or {}).get("cached_tokens")), fmt)
    if fmt == "anthropic_messages":
        blocks = []
        for b in p.get("content") or []:
            if b.get("type") == "thinking":
                blocks.append({"type": "thinking", "thinking": b.get("thinking", "")})
            else:
                blocks.append(dict(b))
        u = p.get("usage") or {}
        return _resp(p.get("id"), p.get("model"), p.get("stop_reason"), blocks,
                     _usage(u.get("input_tokens"), u.get("output_tokens"),
                            cache_read=u.get("cache_read_input_tokens"),
                            cache_creation=u.get("cache_creation_input_tokens")), fmt)
    if fmt == "gemini_native":
        cand = (p.get("candidates") or [{}])[0]
        blocks = []
        for j, part in enumerate((cand.get("content") or {}).get("parts") or []):
            if "text" in part:
                blocks.append({"type": "thinking" if part.get("thought") else "text",
                               **({"thinking": part["text"]} if part.get("thought")
                                  else {"text": part["text"]})})
            elif "functionCall" in part:
                fc = part["functionCall"]
                blocks.append({"type": "tool_use", "id": f"call_{fc.get('name','')}_{j}",
                               "name": fc.get("name", ""), "input": fc.get("args") or {},
                               "synthesized_id": True})
        stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) \
            and cand.get("finishReason") in (None, "STOP") else cand.get("finishReason")
        u = p.get("usageMetadata") or {}
        return _resp(p.get("responseId"), p.get("modelVersion"), stop, blocks,
                     _usage(u.get("promptTokenCount"), u.get("candidatesTokenCount"),
                            cache_read=u.get("cachedContentTokenCount")), fmt)
    if fmt == "bedrock_converse":
        msg = (p.get("output") or {}).get("message") or {}
        u = p.get("usage") or {}
        return _resp(p.get("id", ""), p.get("model", ""), p.get("stopReason"),
                     _bedrock_blocks(msg.get("content")),
                     _usage(u.get("inputTokens"), u.get("outputTokens"),
                            cache_read=u.get("cacheReadInputTokens"),
                            cache_creation=u.get("cacheWriteInputTokens")), fmt)
    if fmt == "ollama":
        msg = p.get("message") or {}
        blocks = []
        if msg.get("thinking"):
            blocks.append({"type": "thinking", "thinking": msg["thinking"]})
        blocks += _blocks(msg.get("content"))
        for c in msg.get("tool_calls") or []:
            fn = c.get("function") or {}
            blocks.append({"type": "tool_use", "id": c.get("id", f"call_{fn.get('name','')}"),
                           "name": fn.get("name", ""), "input": _parse_args(fn.get("arguments")),
                           **({} if c.get("id") else {"synthesized_id": True})})
        stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else \
            "max_tokens" if p.get("done_reason") == "length" else "end_turn"
        return _resp("", p.get("model"), stop, blocks,
                     _usage(p.get("prompt_eval_count"), p.get("eval_count")), fmt)
    raise FormatError(f"未知模型格式: {fmt}")


# ---------------------------------------------------------------- 响应构建（canonical -> 各格式）
def build_response(fmt: str, r: dict) -> dict:
    blocks, usage, stop = r.get("content") or [], r.get("usage") or {}, r.get("stop_reason", "end_turn")
    text, thinking = _text(blocks), "".join(b.get("thinking", "") for b in blocks
                                            if b["type"] == "thinking")
    calls = [b for b in blocks if b["type"] == "tool_use"]
    rev = {v: k for k, v in _FINISH.items()}
    if fmt in ("openai_chat", "openai_compatible", "openrouter"):
        msg: dict[str, Any] = {"role": "assistant", "content": text or None}
        if thinking:
            msg["reasoning_content"] = thinking
        if calls:
            from app.core.model_formats import _dump_args
            msg["tool_calls"] = [{"id": c.get("id", ""), "type": "function",
                                  "function": {"name": c.get("name", ""),
                                               "arguments": _dump_args(c.get("input"))}} for c in calls]
        finish = {"end_turn": "stop", "tool_use": "tool_calls", "max_tokens": "length",
                  "refusal": "content_filter"}.get(stop, "stop")
        return {"id": r.get("id", ""), "model": r.get("model", ""), "object": "chat.completion",
                "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                "usage": {"prompt_tokens": usage.get("input_tokens", 0),
                          "completion_tokens": usage.get("output_tokens", 0),
                          **({"cost": usage["cost"]} if usage.get("cost") else {})}}
    if fmt == "openai_responses":
        from app.core.model_formats import _dump_args
        output = ([{"type": "message", "role": "assistant",
                    "content": [{"type": "output_text", "text": text}]}] if text else []) + \
            [{"type": "function_call", "call_id": c.get("id", ""), "name": c.get("name", ""),
              "arguments": _dump_args(c.get("input"))} for c in calls]
        return {"id": r.get("id", ""), "model": r.get("model", ""), "object": "response",
                "status": "incomplete" if stop == "max_tokens" else "completed",
                **({"incomplete_details": {"reason": "max_output_tokens"}}
                   if stop == "max_tokens" else {}),
                "output": output,
                "usage": {"input_tokens": usage.get("input_tokens", 0),
                          "output_tokens": usage.get("output_tokens", 0)}}
    if fmt == "anthropic_messages":
        content = ([{"type": "thinking", "thinking": thinking}] if thinking else []) + \
            [dict(b) for b in blocks if b["type"] in ("text", "tool_use")]
        return {"id": r.get("id", ""), "type": "message", "role": "assistant",
                "model": r.get("model", ""), "content": content, "stop_reason": stop,
                "usage": {"input_tokens": usage.get("input_tokens", 0),
                          "output_tokens": usage.get("output_tokens", 0)}}
    if fmt == "gemini_native":
        parts = ([{"text": thinking, "thought": True}] if thinking else []) + \
            ([{"text": text}] if text else []) + \
            [{"functionCall": {"name": c.get("name", ""), "args": c.get("input") or {}}}
             for c in calls]
        return {"candidates": [{"content": {"role": "model", "parts": parts},
                                "finishReason": "MAX_TOKENS" if stop == "max_tokens" else "STOP"}],
                "usageMetadata": {"promptTokenCount": usage.get("input_tokens", 0),
                                  "candidatesTokenCount": usage.get("output_tokens", 0)},
                "modelVersion": r.get("model", "")}
    if fmt == "bedrock_converse":
        content = ([{"reasoningContent": {"reasoningText": {"text": thinking}}}] if thinking else []) + \
            ([{"text": text}] if text else []) + \
            [{"toolUse": {"toolUseId": c.get("id", ""), "name": c.get("name", ""),
                          "input": c.get("input") or {}}} for c in calls]
        return {"output": {"message": {"role": "assistant", "content": content}},
                "stopReason": stop,
                "usage": {"inputTokens": usage.get("input_tokens", 0),
                          "outputTokens": usage.get("output_tokens", 0)}}
    if fmt == "ollama":
        msg = {"role": "assistant", "content": text,
               **({"thinking": thinking} if thinking else {}),
               **({"tool_calls": [{"function": {"name": c.get("name", ""),
                                                "arguments": c.get("input") or {}}}
                                  for c in calls]} if calls else {})}
        return {"model": r.get("model", ""), "message": msg, "done": True,
                "done_reason": "length" if stop == "max_tokens" else "stop",
                "prompt_eval_count": usage.get("input_tokens", 0),
                "eval_count": usage.get("output_tokens", 0)}
    raise FormatError(f"未知模型格式: {fmt}")
