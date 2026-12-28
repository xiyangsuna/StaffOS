"""v2.0 开放 API 路由（批次 G）：/v2 模板列表/提交、派活，Key 鉴权中间件。

接线方式：独立 router + Starlette 中间件，main.py 只加 include/add_middleware
两行。Key/审核队列/模板市场复用 wiring 的同一实例，与 /api/ext 统计同源，
不另起孤岛状态。

鉴权约定（与 open_api.py / AGENTS.md 红线一致）：
- 仅 /v2/* 走开放 Key：Authorization: Bearer <key> 或 X-API-Key 头；
  按路径+方法映射所需 scope，默认拒绝，未知 /v2 路径也要先过鉴权再 404。
- 校验走 ApiKeyStore.consume（哈希比对 + scope + 滑动窗口限流）；
  失败映射：scope 不足 403、限流 429（带 Retry-After）、其余 401，
  响应体带 reason 原因码，与 OpenApiClient SDK 的错误映射对齐。
- 派活复用主链路 create_task → gateway_call，永不授权拦截不变；
  员工归属以 Key 的 owner 为 employer_id，跨户与不存在同码 404 防枚举。
- 模板提交进 TemplateReviewQueue，提交前规格校验含永不授权拦截；
  作者不可自审由队列层保证，本层不提供审核裁决入口（审核走内部面）。
"""
from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware

from app.employees.job_catalog import JOB_TEMPLATES
from app.channels.open_api import OpenApiError
from app.platform.wiring import keys, market, reviews

router = APIRouter(prefix="/v2", tags=["open-api"])

# (method, 路径前缀) -> 所需 scope；顺序敏感：submissions 须在 templates 前
_SCOPE_RULES: tuple[tuple[str, str, str], ...] = (
    ("POST", "/v2/templates/submissions", "templates:submit"),
    ("GET", "/v2/templates", "templates:read"),
    ("POST", "/v2/tasks", "tasks:dispatch"),
    ("GET", "/v2/tasks", "tasks:read"),
)


def _required_scope(method: str, path: str) -> str | None:
    for rule_method, prefix, scope in _SCOPE_RULES:
        if method == rule_method and (path == prefix
                                      or path.startswith(prefix + "/")):
            return scope
    return None


def _presented_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-api-key", "").strip()


class OpenApiKeyMiddleware(BaseHTTPMiddleware):
    """开放 API Key 鉴权中间件：只拦截 /v2/*，其余路径原样放行。"""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path != "/v2" and not path.startswith("/v2/"):
            return await call_next(request)
        presented = _presented_key(request)
        if not presented:
            return JSONResponse(
                {"detail": "缺少 API Key", "reason": "api_key_required"},
                status_code=401)
        try:
            key = keys.consume(presented,
                               _required_scope(request.method, path))
        except OpenApiError as exc:
            if exc.reason == "rate_limited":
                retry_after = math.ceil(exc.retry_after or 0)
                return JSONResponse(
                    {"detail": "请求过于频繁，请稍后重试",
                     "reason": exc.reason, "retry_after": retry_after},
                    status_code=429,
                    headers={"Retry-After": str(retry_after)})
            if exc.reason.startswith("scope_denied"):
                return JSONResponse(
                    {"detail": "API Key 无此操作权限", "reason": exc.reason},
                    status_code=403)
            return JSONResponse(
                {"detail": "API Key 无效", "reason": exc.reason},
                status_code=401)
        request.state.api_key_id = key.id
        request.state.api_owner = key.owner
        request.state.api_scopes = sorted(key.scopes)
        return await call_next(request)


def _owner(request: Request) -> str:
    owner = getattr(request.state, "api_owner", None)
    if not owner:  # 中间件未挂载时默认拒绝，不裸奔
        raise HTTPException(401, "缺少 API Key")
    return owner


@router.get("/templates")
def list_templates():
    """岗位模板目录 + 模板市场已发布模板（只读）。"""
    return {"templates": JOB_TEMPLATES,
            "market_templates": market.list_market()}


@router.post("/templates/submissions", status_code=201)
def submit_template(request: Request, spec: dict[str, Any] = Body(...)):
    """第三方模板提交进审核队列；规格不合规（含永不授权工具）422 拒绝。"""
    try:
        item = reviews.submit(_owner(request), spec)
    except OpenApiError as exc:
        raise HTTPException(422, {"detail": "模板规格不合规",
                                  "reason": exc.reason}) from exc
    return item.to_dict()


@router.get("/templates/submissions/{item_id}")
def get_submission(request: Request, item_id: str):
    """查自己的提交审核状态；他人提交与不存在同码 404。"""
    try:
        item = reviews.get(item_id)
    except OpenApiError as exc:
        raise HTTPException(404, "提交不存在") from exc
    if item.submitter != _owner(request):
        raise HTTPException(404, "提交不存在")
    return item.to_dict()


class DispatchReq(BaseModel):
    employee_id: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=2000)
    skill_pack_id: str | None = None


@router.post("/tasks", status_code=201)
def dispatch_task(request: Request, req: DispatchReq):
    """派活给自有已上岗员工：复用 create_task → 网关，审批流不变。"""
    from app import main as main_mod  # 延迟导入，避免与 main 循环引用
    return main_mod.create_task(
        main_mod.TaskReq(employer_id=_owner(request),
                         employee_id=req.employee_id,
                         message=req.message,
                         skill_pack_id=req.skill_pack_id),
        SimpleNamespace(app=main_mod.app))


@router.get("/tasks/{task_id}")
def get_task(request: Request, task_id: str):
    """查自有任务；跨户与不存在同码 404 防枚举。"""
    from app import main as main_mod
    task = main_mod.STATE["tasks"].get(task_id)
    if not task or task.get("employer_id", "default") != _owner(request):
        raise HTTPException(404, "任务不存在")
    return task
