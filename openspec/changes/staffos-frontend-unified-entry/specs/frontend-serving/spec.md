# frontend-serving 规格

## 需求：唯一正式入口
后端 8801 的 `/` 必须返回新 React 构建产物 index.html；SPA 深链回退同一
index；`/assets/*`、`/manifest.webmanifest`、`/sw.js`、图标可直达。

## 需求：API 不被吞
未知 `/api/*`、`/v2/*` GET 必须返回 JSON 404，不得回退前端 index。

## 需求：未构建诚实失败
dist 不存在时 `/` 返回 503 并写明构建命令与旧页退役，API 正常工作；
不得回退旧 `frontend/index.html`。

## 需求：Docker 含前端构建
Dockerfile 必须多阶段构建 frontend-app 并把 dist 拷入运行镜像，
不得再拷旧 `frontend/`。
