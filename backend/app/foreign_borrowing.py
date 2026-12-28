"""兼容 shim：foreign_borrowing 已分类至 app.collab.foreign_borrowing。"""
import sys as _sys

from app.collab import foreign_borrowing as _impl

_sys.modules[__name__] = _impl
