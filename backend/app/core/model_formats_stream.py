"""模型流式事件归一：各格式流式增量 -> StaffOS 统一事件。

统一事件：message_start / text_delta / thinking_delta / tool_use_start /
tool_input_delta / tool_use_end / message_delta(stop_reason+usage) /
message_stop / ping / error。纯函数+轻状态（工具调用 index 对齐），
不发网络请求；未知事件如实标 raw_type 透传为 unknown，不编造。
"""
from __future__ import annotations

import json
from typing import Any

from app.core.model_formats import FormatError, _check
from app.core.model_formats_parse import _FINISH, _usage


class StreamNormalizer:
    """有状态归一器：同一条流逐事件 feed，工具增量按 index/id 对齐。"""

    def __init__(self, fmt: str):
        self.fmt = _check(fmt)
        self._tools: dict[Any, dict] = {}   # index/id -> {id,name,args_buf}
        self._started = False

    def feed(self, event: dict) -> list[dict]:
        if not isinstance(event, dict):
            raise FormatError("流式事件须为对象")
        handler = {"anthropic_messages": self._anthropic,
                   "openai_responses": self._responses,
                   "gemini_native": self._gemini,
                   "bedrock_converse": self._bedrock,
                   "ollama": self._ollama}.get(self.fmt, self._openai_chat)
        return handler(event)

    def _start(self, model: str = "") -> list[dict]:
        if self._started:
            return []
        self._started = True
        return [{"type": "message_start", "model": model}]

    def _tool_start(self, key: Any, tid: str, name: str) -> list[dict]:
        if key in self._tools:
            return []
        self._tools[key] = {"id": tid, "name": name, "args": ""}
        return [{"type": "tool_use_start", "id": tid, "name": name}]

    def _tool_delta(self, key: Any, fragment: str) -> list[dict]:
        tool = self._tools.setdefault(key, {"id": "", "name": "", "args": ""})
        tool["args"] += fragment or ""
        return [{"type": "tool_input_delta", "id": tool["id"], "partial_json": fragment or ""}] \
            if fragment else []

    def _tool_end(self, key: Any) -> list[dict]:
        tool = self._tools.pop(key, None)
        if tool is None:
            return []
        try:
            parsed = json.loads(tool["args"]) if tool["args"].strip() else {}
        except json.JSONDecodeError:
            parsed = {"_raw": tool["args"]}
        return [{"type": "tool_use_end", "id": tool["id"], "name": tool["name"],
                 "input": parsed if isinstance(parsed, dict) else {"value": parsed}}]

    def _end_all_tools(self) -> list[dict]:
        out = []
        for key in list(self._tools):
            out += self._tool_end(key)
        return out

    # ---------------------------------------------------------- OpenAI Chat 家族
    def _openai_chat(self, e: dict) -> list[dict]:
        out = self._start(e.get("model", ""))
        ch = (e.get("choices") or [{}])[0]
        delta = ch.get("delta") or ch.get("message") or {}
        thinking = delta.get("reasoning_content") or delta.get("reasoning")
        if thinking:
            out.append({"type": "thinking_delta", "thinking": thinking})
        if delta.get("content"):
            out.append({"type": "text_delta", "text": delta["content"]})
        for c in delta.get("tool_calls") or []:
            idx, fn = c.get("index", 0), c.get("function") or {}
            if fn.get("name") or c.get("id"):
                out += self._tool_start(idx, c.get("id", ""), fn.get("name", ""))
                if c.get("id"):
                    self._tools[idx]["id"] = c["id"]
            out += self._tool_delta(idx, fn.get("arguments") or "")
        if ch.get("finish_reason"):
            out += self._end_all_tools()
            u = e.get("usage") or {}
            out.append({"type": "message_delta",
                        "stop_reason": _FINISH.get(ch["finish_reason"], "end_turn"),
                        "usage": _usage(u.get("prompt_tokens"), u.get("completion_tokens"),
                                        cost=u.get("cost"))})
            out.append({"type": "message_stop"})
        return out

    # ---------------------------------------------------------- OpenAI Responses
    def _responses(self, e: dict) -> list[dict]:
        t, out = e.get("type", ""), []
        if t == "response.created":
            out += self._start((e.get("response") or {}).get("model", ""))
        elif t == "response.output_text.delta":
            out.append({"type": "text_delta", "text": e.get("delta", "")})
        elif t == "response.reasoning_summary_text.delta":
            out.append({"type": "thinking_delta", "thinking": e.get("delta", "")})
        elif t == "response.output_item.added":
            item = e.get("item") or {}
            if item.get("type") == "function_call":
                out += self._tool_start(item.get("id") or item.get("call_id", ""),
                                        item.get("call_id", ""), item.get("name", ""))
        elif t == "response.function_call_arguments.delta":
            out += self._tool_delta(e.get("item_id", ""), e.get("delta", ""))
        elif t == "response.output_item.done":
            item = e.get("item") or {}
            if item.get("type") == "function_call":
                key = item.get("id") or item.get("call_id", "")
                if key in self._tools and not self._tools[key]["args"]:
                    self._tools[key]["args"] = item.get("arguments") or ""
                out += self._tool_end(key)
        elif t in ("response.completed", "response.incomplete"):
            resp = e.get("response") or {}
            u = resp.get("usage") or {}
            stop = "max_tokens" if t == "response.incomplete" else "end_turn"
            out += self._end_all_tools()
            out.append({"type": "message_delta", "stop_reason": stop,
                        "usage": _usage(u.get("input_tokens"), u.get("output_tokens"))})
            out.append({"type": "message_stop"})
        elif t == "error":
            out.append({"type": "error", "error": e.get("error") or e.get("message", "")})
        else:
            out.append({"type": "unknown", "raw_type": t})
        return out

    # ---------------------------------------------------------- Anthropic
    def _anthropic(self, e: dict) -> list[dict]:
        t, out = e.get("type", ""), []
        if t == "message_start":
            msg = e.get("message") or {}
            out += self._start(msg.get("model", ""))
            u = msg.get("usage") or {}
            if u:
                out.append({"type": "message_delta", "stop_reason": None,
                            "usage": _usage(u.get("input_tokens"), u.get("output_tokens"),
                                            cache_read=u.get("cache_read_input_tokens"),
                                            cache_creation=u.get("cache_creation_input_tokens"))})
        elif t == "content_block_start":
            block, idx = e.get("content_block") or {}, e.get("index", 0)
            if block.get("type") == "tool_use":
                out += self._tool_start(idx, block.get("id", ""), block.get("name", ""))
        elif t == "content_block_delta":
            d, idx = e.get("delta") or {}, e.get("index", 0)
            if d.get("type") == "text_delta":
                out.append({"type": "text_delta", "text": d.get("text", "")})
            elif d.get("type") == "thinking_delta":
                out.append({"type": "thinking_delta", "thinking": d.get("thinking", "")})
            elif d.get("type") == "input_json_delta":
                out += self._tool_delta(idx, d.get("partial_json", ""))
        elif t == "content_block_stop":
            out += self._tool_end(e.get("index", 0))
        elif t == "message_delta":
            d, u = e.get("delta") or {}, e.get("usage") or {}
            out.append({"type": "message_delta",
                        "stop_reason": _FINISH.get(d.get("stop_reason") or "", None),
                        "usage": _usage(u.get("input_tokens"), u.get("output_tokens"))})
        elif t == "message_stop":
            out += self._end_all_tools() + [{"type": "message_stop"}]
        elif t == "ping":
            out.append({"type": "ping"})
        elif t == "error":
            out.append({"type": "error", "error": e.get("error") or {}})
        else:
            out.append({"type": "unknown", "raw_type": t})
        return out

    # ---------------------------------------------------------- Gemini（增量块同响应形态）
    def _gemini(self, e: dict) -> list[dict]:
        out = self._start(e.get("modelVersion", ""))
        cand = (e.get("candidates") or [{}])[0]
        for j, part in enumerate((cand.get("content") or {}).get("parts") or []):
            if "text" in part and part["text"]:
                out.append({"type": "thinking_delta" if part.get("thought") else "text_delta",
                            **({"thinking": part["text"]} if part.get("thought")
                               else {"text": part["text"]})})
            elif "functionCall" in part:
                fc = part["functionCall"]
                key = f"gemini_{j}_{fc.get('name','')}"
                out += self._tool_start(key, f"call_{fc.get('name','')}_{j}", fc.get("name", ""))
                self._tools[key]["args"] = json.dumps(fc.get("args") or {}, ensure_ascii=False)
                out += self._tool_end(key)
        if cand.get("finishReason"):
            u = e.get("usageMetadata") or {}
            out.append({"type": "message_delta",
                        "stop_reason": _FINISH.get(cand["finishReason"], "end_turn"),
                        "usage": _usage(u.get("promptTokenCount"), u.get("candidatesTokenCount"))})
            out.append({"type": "message_stop"})
        return out

    # ---------------------------------------------------------- Bedrock Converse Stream
    def _bedrock(self, e: dict) -> list[dict]:
        out = []
        if "messageStart" in e:
            out += self._start()
        elif "contentBlockStart" in e:
            start = (e["contentBlockStart"].get("start") or {}).get("toolUse") or {}
            if start:
                out += self._tool_start(e["contentBlockStart"].get("contentBlockIndex", 0),
                                        start.get("toolUseId", ""), start.get("name", ""))
        elif "contentBlockDelta" in e:
            blk, idx = e["contentBlockDelta"], e["contentBlockDelta"].get("contentBlockIndex", 0)
            d = blk.get("delta") or {}
            if d.get("text"):
                out.append({"type": "text_delta", "text": d["text"]})
            elif "toolUse" in d:
                out += self._tool_delta(idx, (d["toolUse"] or {}).get("input", ""))
            elif "reasoningContent" in d:
                out.append({"type": "thinking_delta",
                            "thinking": (d["reasoningContent"] or {}).get("text", "")})
        elif "contentBlockStop" in e:
            out += self._tool_end(e["contentBlockStop"].get("contentBlockIndex", 0))
        elif "messageStop" in e:
            out += self._end_all_tools()
            out.append({"type": "message_delta",
                        "stop_reason": _FINISH.get(e["messageStop"].get("stopReason") or "", "end_turn"),
                        "usage": _usage()})
            out.append({"type": "message_stop"})
        elif "metadata" in e:
            u = (e["metadata"] or {}).get("usage") or {}
            out.append({"type": "message_delta", "stop_reason": None,
                        "usage": _usage(u.get("inputTokens"), u.get("outputTokens"))})
        else:
            out.append({"type": "unknown", "raw_type": next(iter(e), "")})
        return out

    # ---------------------------------------------------------- Ollama NDJSON
    def _ollama(self, e: dict) -> list[dict]:
        out = self._start(e.get("model", ""))
        msg = e.get("message") or {}
        if msg.get("thinking"):
            out.append({"type": "thinking_delta", "thinking": msg["thinking"]})
        if msg.get("content"):
            out.append({"type": "text_delta", "text": msg["content"]})
        for j, c in enumerate(msg.get("tool_calls") or []):
            fn = c.get("function") or {}
            key = f"ollama_{j}_{fn.get('name','')}"
            out += self._tool_start(key, c.get("id", f"call_{fn.get('name','')}"), fn.get("name", ""))
            args = fn.get("arguments")
            self._tools[key]["args"] = args if isinstance(args, str) else \
                json.dumps(args or {}, ensure_ascii=False)
            out += self._tool_end(key)
        if e.get("done"):
            out.append({"type": "message_delta",
                        "stop_reason": "max_tokens" if e.get("done_reason") == "length" else "end_turn",
                        "usage": _usage(e.get("prompt_eval_count"), e.get("eval_count"))})
            out.append({"type": "message_stop"})
        return out


def normalize_stream(fmt: str, events: list[dict]) -> list[dict]:
    normalizer, out = StreamNormalizer(fmt), []
    for event in events or []:
        out += normalizer.feed(event)
    return out
