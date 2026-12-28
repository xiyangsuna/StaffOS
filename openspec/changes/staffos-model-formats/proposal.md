# 模型全格式支持（统一格式适配层）

## 为什么
雇主 2026-12-28 要求模型支持所有格式，包括但不限于 OpenRouter、
OpenAI、Anthropic。现有 llm.py 只走 OpenAI 兼容一种格式；内核可换
（自研/插件/cc-switch 式现成 Agent 内核）后，各内核与供应商的
请求/响应/流式/工具调用格式互不相同，没有统一转换层就无法真正
互通：Anthropic Messages、Gemini Native、Bedrock Converse、
Ollama 本地、OpenAI Responses 各是一套。

## 做什么
- 新增 `backend/app/core/model_formats.py`：以 StaffOS 统一中间格式
  （canonical：system/messages 内容块 text/thinking/image/tool_use/
  tool_result、tools、tool_choice、采样参数）为枢纽，任意格式经
  canonical 互转，不写 N×N 两两转换。
- 格式覆盖：OpenAI Chat、OpenAI Responses、Anthropic Messages、
  Gemini Native、OpenRouter（models 兜底/provider 路由/usage）、
  Bedrock Converse、Ollama/本地、OpenAI 兼容通用 + 国内预设
  （DeepSeek/Qwen/GLM/Kimi/MiniMax，含 reasoning_content 等差异）。
- 请求转换、响应归一、流式事件归一（model_formats_stream.py）、
  工具定义/工具调用/工具结果/工具选择格式转换。
- 供应商预设只记 base_url 与 api_key_env 名，状态诚实标注
  configured_unverified/planned，密钥不回显。
- API `/api/model-formats/*`（列表/详情/请求转换/响应转换/流式归一），
  main.py 一行 include，旧路径 shim。

## 不做
- 不真连任何模型供应商（无密钥实连验证），不发网络请求；
  转换层是纯函数，真连与出站治理仍走 llm_egress 既有链路。
- 不引入 litellm 等重依赖：借其「统一中间格式」思路自研薄适配，
  避免依赖治理与许可证面扩大；格式细节以各官方 API 形态为准。
