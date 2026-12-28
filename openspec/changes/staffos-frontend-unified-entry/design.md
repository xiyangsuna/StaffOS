# 设计

## 借鉴
成熟做法：SPA 由后端同源托管（FastAPI StaticFiles + history fallback），
Docker 多阶段构建（node 构建、python 运行）是 Vite+FastAPI 官方推荐形态；
只借模式，不引入新依赖。dist 路径可经 `STAFFOS_FRONTEND_DIST` 覆盖
（相对路径按仓库根解析），便于部署时外置构建产物。

## 决策
1. 新模块 `platform/frontend_serving.py`（+旧路径 shim）：`resolve_frontend_dist`
   与 `register_frontend(app, root)`；main.py 末尾一行调用，保证 catch-all
   注册在所有 API 路由之后。
2. catch-all 只接 GET：先判 api/v2 前缀返 JSON 404；再判 dist 内真实文件
   （resolve 后校验在 dist 内防目录穿越）；否则 SPA 回退 index.html。
   index/sw/manifest 带 no-cache，避免新版发布后浏览器拿旧壳。
3. dist 缺失不回退旧页：503 页面写清构建命令与「旧 frontend/index.html
   已退役」——诚实失败优于悄悄给旧版（雇主正是被旧版误导）。
4. Dockerfile 多阶段：node:22-alpine `npm ci`（锁文件缓存层）+ build；
   运行镜像不含 node_modules 与旧 frontend/。
