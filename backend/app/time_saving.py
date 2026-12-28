"""兼容 shim：time_saving 已分类至 app.eval.time_saving（见 docs/code-structure.md）。"""
import sys as _sys

from app.eval import time_saving as _impl

_sys.modules[__name__] = _impl
