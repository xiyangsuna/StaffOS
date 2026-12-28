"""兼容 shim：frontend_serving 已分类至 app.platform.frontend_serving（见 docs/code-structure.md）。

别名同一模块对象，旧 import 与 monkeypatch 行为不变；新代码请用新路径。
"""
import sys as _sys

from app.platform import frontend_serving as _impl

_sys.modules[__name__] = _impl
