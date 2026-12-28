# model-formats 规格

## Requirement: 全格式请求转换
系统 SHALL 支持 OpenAI Chat/Responses、Anthropic Messages、Gemini
Native、OpenRouter、Bedrock Converse、Ollama、OpenAI 兼容（含国内
预设）的请求格式互转，经统一中间格式枢纽，工具定义与工具选择
MUST 随格式正确转换。

### Scenario: Anthropic 请求转 OpenAI Chat
- WHEN POST /api/model-formats/convert/request from=anthropic_messages to=openai_chat
- THEN system 变为 system 消息，tool_use/tool_result 变为 tool_calls/tool 消息

## Requirement: 响应与流式归一
系统 SHALL 把各格式响应归一为统一 stop_reason/usage/内容块，
流式事件 SHALL 归一为统一事件序列，工具调用增量 MUST 可拼回完整参数。

### Scenario: Anthropic 流式工具调用
- WHEN 归一 content_block_start(tool_use)+input_json_delta 事件
- THEN 得到 tool_use_start 与 tool_input_delta 事件

## Requirement: 诚实状态与密钥卫生
供应商预设 MUST 只报 api_key_env 名与是否已配，MUST NOT 回显密钥值；
未实连 MUST NOT 标 connected。未知格式 MUST 显式报错。

### Scenario: 查询预设列表
- WHEN GET /api/model-formats 且 env 已配某密钥
- THEN 该预设 key_configured=true 且响应不含密钥值
