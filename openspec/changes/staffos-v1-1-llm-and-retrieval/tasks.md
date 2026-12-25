# Tasks

- [x] 1.1 改进 kb_search 检索，考试 20/20（不改金标、不硬编码）
- [x] 1.2 新增 backend/app/llm.py 适配层（环境变量配置、降级、来源标注）
- [x] 1.3 接入 create_task 知识库问答路径（无命中不调用 LLM）
- [x] 1.4 同步 docs/demo.html 检索规则
- [x] 2.1 补测试：考试满分、LLM 未配置/失败降级、无命中零调用
- [x] 2.2 .venv/bin/python -m pytest backend/tests -q 全绿
- [x] 3.1 更新 README 状态段（v1.1、考试实测、测试数）
- [x] 3.2 openspec validate staffos-v1-1-llm-and-retrieval --strict 通过
