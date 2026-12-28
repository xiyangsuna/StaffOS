"""兼容 shim：knowledge_hub 已分类至 app.knowledge.knowledge_hub（见 docs/code-structure.md）。

别名同一模块对象，旧 import 与 monkeypatch 行为不变；新代码请用新路径。
"""
import sys as _sys

from app.knowledge import knowledge_hub as _impl

_sys.modules[__name__] = _impl
