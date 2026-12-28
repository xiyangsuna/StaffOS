"""兼容 shim：chief_thinking 已分类至 app.collab.chief_thinking。"""
import sys as _sys
from app.collab import chief_thinking as _impl
_sys.modules[__name__] = _impl
