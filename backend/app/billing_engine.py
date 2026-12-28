"""兼容 shim：billing_engine 已分类至 app.governance.billing_engine（见 docs/code-structure.md）。

别名同一模块对象，旧 import 与 monkeypatch 行为不变；新代码请用新路径。
"""
import sys as _sys

from app.governance import billing_engine as _impl

_sys.modules[__name__] = _impl
