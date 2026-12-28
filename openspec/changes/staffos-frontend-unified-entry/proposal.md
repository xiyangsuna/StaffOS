# 前端入口统一（8801 同源托管 React 构建产物）

## 为什么
雇主质疑「为什么有两个前端入口页面」：5173 是新 React 前端（Vite 开发服），
8801 后端同源托管的却是旧单页 `frontend/index.html`，打开 8801 看到旧版、
打开 5173 后端没起又报错。两个入口必然让人困惑，且旧页已与新功能脱节。

## 做什么
- 后端 8801 同源托管新 React 构建产物 `frontend-app/dist`（唯一正式入口）：
  `/` 与 SPA 路由回退 index.html，`/assets/*` 静态资源，manifest/sw/icons
  根文件直达；`/api/*`、`/v2/*` 不被 SPA 回退吞掉。
- dist 未构建时 `/` 返回 503 诚实说明（构建命令 + 旧页已退役），API 不受影响，
  不再悄悄回退旧单页冒充新版。
- Docker 多阶段构建：node 阶段 `npm ci && npm run build`，python 阶段只拷
  dist；`docker compose up --build` 后打开 8801 即新版。
- 旧 `frontend/index.html` 退役：保留文件仅作历史参考，`frontend/README.md`
  写明退役原因与回滚路径，不再被后端/Docker 托管。
- 5173 定位为纯开发入口（Vite 热更新 + proxy /api→8801），文档明说。

## 不做什么
不删旧文件（回滚靠 git 历史）；不改前端业务代码与 API 契约；不引入新依赖。
openspec CLI 不在 PATH，未能 validate，如实标注。
