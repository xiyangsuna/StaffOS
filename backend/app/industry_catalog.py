"""兼容 shim：industry_catalog 已分类至 app.employees.industry_catalog。"""
import sys as _sys

from app.employees import industry_catalog as _impl

_sys.modules[__name__] = _impl
