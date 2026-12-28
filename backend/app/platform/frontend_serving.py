"""前端入口统一：后端 8801 同源托管新 React 构建产物（唯一正式入口）。

为什么：此前 5173 是新 React 前端、8801 托管旧单页 frontend/index.html，
两个入口让雇主困惑且旧页与新功能脱节。现 8801 直接托管
frontend-app/dist；5173 只作 Vite 开发入口（热更新 + proxy /api）。
dist 未构建时诚实 503 并写明构建命令，绝不悄悄回退旧页冒充新版。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping, Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

# 这些文件决定前端版本，禁止浏览器缓存旧壳（新版发布后须立即生效）
_NO_CACHE = {"index.html", "sw.js", "manifest.webmanifest"}

_NOT_BUILT_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>StaffOS 前端未构建</title></head>
<body style="font-family:-apple-system,'PingFang SC',sans-serif;margin:48px;color:#171717">
<h1>StaffOS 前端尚未构建</h1>
<p>后端 API 正常（<a href="/api/health">/api/health</a>），但新 React 前端
构建产物 <code>frontend-app/dist</code> 不存在。</p>
<p>构建后刷新本页：</p>
<pre>cd frontend-app &amp;&amp; npm install &amp;&amp; npm run build</pre>
<p>或用 Docker 一步到位：<code>docker compose up --build -d</code>，
再打开 http://127.0.0.1:8801 。</p>
<p>旧单页 <code>frontend/index.html</code> 已退役，不再托管（见 frontend/README.md）。</p>
</body></html>"""


def resolve_frontend_dist(root: Path,
                          environ: Optional[Mapping[str, str]] = None) -> Path:
    """dist 目录：STAFFOS_FRONTEND_DIST 覆盖（相对路径按仓库根），默认 frontend-app/dist。"""
    env = os.environ if environ is None else environ
    raw = (env.get("STAFFOS_FRONTEND_DIST") or "").strip()
    if raw:
        path = Path(raw)
        return path if path.is_absolute() else root / path
    return root / "frontend-app" / "dist"


def _file_response(path: Path) -> FileResponse:
    headers = {"Cache-Control": "no-cache"} if path.name in _NO_CACHE else {}
    return FileResponse(path, headers=headers)


def register_frontend(app: FastAPI, root: Path,
                      environ: Optional[Mapping[str, str]] = None) -> Path:
    """把前端托管路由注册到 app（必须在所有 API 路由之后调用）。

    返回解析出的 dist 路径（可能不存在，此时注册 503 诚实页）。
    """
    dist = resolve_frontend_dist(root, environ)
    index = dist / "index.html"

    if not index.is_file():
        @app.get("/")
        @app.get("/{full_path:path}")
        def frontend_not_built(full_path: str = ""):
            if full_path.startswith(("api/", "v2/")):
                return JSONResponse({"detail": "不存在"}, status_code=404)
            return HTMLResponse(_NOT_BUILT_HTML, status_code=503)

        return dist

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="frontend-assets")

    @app.get("/")
    def frontend_index():
        return _file_response(index)

    @app.get("/{full_path:path}")
    def frontend_spa(full_path: str):
        # API 未知路径必须 JSON 404，不能被 SPA 回退吞成前端页
        if full_path.startswith(("api/", "v2/")):
            return JSONResponse({"detail": "不存在"}, status_code=404)
        candidate = (dist / full_path).resolve()
        # 目录穿越防护：只服务 dist 内的真实文件（manifest/sw/图标等根文件）
        if candidate.is_file() and candidate.is_relative_to(dist.resolve()):
            return _file_response(candidate)
        return _file_response(index)  # SPA 深链回退

    return dist
