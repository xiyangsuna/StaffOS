# 设计

## 借用决策
- 借鉴 LiteLLM / cc-switch 本地路由的「统一中间格式 + 格式转换」模式，
  不引入其代码/依赖（LiteLLM 依赖面大、cc-switch 为桌面端职责）。
- 各格式字段以官方 API 形态为准：OpenAI Chat/Responses、Anthropic
  Messages、Gemini generateContent、Bedrock Converse、Ollama /api/chat、
  OpenRouter 在 OpenAI 兼容上叠加 models/provider/usage。

## 枢纽格式（canonical）
- 请求：model/system/messages[{role,content:[块]}]/tools/tool_choice/
  temperature/max_tokens/stop/stream/extra（供应商专有透传）。
- 块：text、thinking、image(url|base64+media_type)、tool_use{id,name,input}、
  tool_result{tool_use_id,name?,content,is_error}。
- 响应：id/model/stop_reason 归一（end_turn/tool_use/max_tokens/
  stop_sequence/refusal/error）/content 块/usage 归一
  （input_tokens/output_tokens/cache_read/cache_creation/cost?）。
- 流式事件归一：message_start/text_delta/thinking_delta/tool_use_start/
  tool_input_delta/tool_use_end/message_delta/message_stop/error/ping。

## 差异处理（如实标注，不静默丢弃）
- Gemini/Ollama 工具调用无 id：解析时合成 id 并标 synthesized；
  Gemini tool_result 需函数名：由历史 tool_use 按 id 回填 name。
- Ollama 工具参数为 dict、OpenAI 为 JSON 字符串、其余为对象：互转。
- DeepSeek/Qwen 等 reasoning_content ↔ thinking 块。
- 未知格式/非法载荷显式报错（FormatError→400），不编造。

## 回滚
纯新增模块 + main.py 一行 include；删除 include 即回滚，不影响既有链路。
