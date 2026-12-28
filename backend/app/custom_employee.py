"""兼容 shim：custom_employee 已分类至 app.employees.custom_employee（见 docs/code-structure.md）。

别名同一模块对象，旧 import 与 monkeypatch 行为不变；新代码请用新路径。
"""
import sys as _sys

from app.employees import custom_employee as _impl

_sys.modules[__name__] = _impl
