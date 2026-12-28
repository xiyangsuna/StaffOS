# StaffOS 私有化部署（v0.19）

单容器部署：FastAPI 后端 8801 同源托管新 React 前端构建产物（`frontend-app/dist`，镜像内多阶段构建）与 `/api`，唯一正式入口，状态数据落命名卷。适用中小企业/个体户自有服务器或内网机器；不需要公网域名也能在本机/内网使用。

> 诚实标注：本页命令按 Docker Compose v2 编写。编写环境无 Docker，镜像构建与容器启动**已由 GitHub Actions Docker workflow 实测（构建+启动+健康检查通过，2026-12-26）**；`docker-compose.yml` 已做 YAML 语法与结构校验。首次部署请按「验收清单」逐项核对，实测结果回填本页。

## 1. 前置条件

1. Docker Engine + Compose v2（`docker compose version` 能输出版本号）。
2. 机器可访问镜像仓库拉取 `python:3.12-slim`（或提前 `docker save/load` 离线导入）。
3. 端口：默认只绑定 `127.0.0.1:8801`，不直接暴露公网。

## 2. 快速开始

```bash
cd StaffOS
cp .env.example .env        # 按需填写；不填也能起，LLM 自动降级检索式草拟
docker compose up -d --build
docker compose ps           # STATUS 应为 healthy
curl http://127.0.0.1:8801/api/health
```

浏览器打开 `http://127.0.0.1:8801/` 即工作台。停止：`docker compose down`（数据卷保留）；连数据一起删（慎用）：`docker compose down -v`。

说明：打开 8801 即新 React 前端（与 API 同源，无需另开端口）。旧单页 `frontend/index.html` 已退役（见 `frontend/README.md`）；5173 仅为 Vite 开发入口（热更新，`/api` 代理到 8801），正式使用不要用 5173。

## 3. 环境变量

密钥只放 `.env`（不进仓库）或部署平台的密钥管理；compose 中已声明的变量可被 shell 环境覆盖。

| 变量 | 默认 | 说明 |
|---|---|---|
| `STAFFOS_BIND` | `127.0.0.1` | 宿主机绑定地址；对外服务先上反向代理再改 |
| `STAFFOS_PORT` | `8801` | 宿主机端口（容器内固定 8801） |
| `STAFFOS_IMAGE_TAG` | `latest` | 镜像 tag，升级/回滚靠它切换 |
| `STAFFOS_API_KEY` | 空 | 设置后 `/api/*`（除 `/api/health`）需带 `x-api-key` 头；对外暴露前必须设置 |
| `STAFFOS_STORE` | `sqlite` | 存储后端；`json` 为回滚开关（见 §6） |
| `STAFFOS_KERNEL` | `self` | 内核选择：self/codex/claude-code/opencode/pi/hermes/deepseek-harness；未接入的外部内核降级自研并标注 |
| `STAFFOS_LLM_BASE_URL` / `STAFFOS_LLM_API_KEY` / `STAFFOS_LLM_MODEL` | 空 | LLM 草拟适配（OpenAI 兼容）；任一为空则降级检索式草拟 |
| `STAFFOS_LLM_ALLOWED_HOSTS` | 空 | 逗号分隔的精确主机名白名单，不带协议/端口；留空不发送（出站默认拒绝） |
| `STAFFOS_LLM_ALLOW_LOCAL_HTTP` | `0` | 仅本地开发：HTTP 须为 127.0.0.1/::1 且列入白名单 |
| `STAFFOS_LLM_TIMEOUT_MS` | `4000` | LLM 联网总时限（毫秒） |
| `STAFFOS_LLM_MAX_RETRIES` | `1` | LLM 最大重试次数（重试也计成本） |
| `STAFFOS_LLM_MAX_TOKENS` | `256` | 单次草拟生成上限 |
| `STAFFOS_LLM_ATTEMPT_COST_UNITS` | `1` | 每次尝试预留的成本单位（独立单位，非供应商账单） |
| `STAFFOS_LLM_TASK_MAX_UNITS` | `2` | 单任务成本单位上限；设 0 关闭出站 |
| `STAFFOS_LLM_EMPLOYEE_DAILY_UNITS` | `20` | 单员工日成本单位上限；设 0 关闭出站 |

## 4. 数据与备份恢复

数据只有一个命名卷 `staffos-data`（容器内 `/app/data`），含 `state.json` 与 `staffos.db`。容器只读文件系统运行，写只发生在这个卷。

备份（停写窗口最稳妥；SQLite 在线备份可用 `sqlite3 .backup`，此处用停机打包保证两文件一致）：

```bash
docker compose stop staffos
docker run --rm -v staffos-data:/data -v "$PWD":/backup alpine \
  tar czf /backup/staffos-data-$(date +%F).tar.gz -C /data .
docker compose start staffos
```

恢复（会覆盖现有数据，先另存当前卷）：

```bash
docker compose stop staffos
docker run --rm -v staffos-data:/data -v "$PWD":/backup alpine \
  sh -c 'rm -rf /data/* && tar xzf /backup/staffos-data-YYYY-MM-DD.tar.gz -C /data'
docker compose start staffos
curl http://127.0.0.1:8801/api/health
```

建议：每日定时备份 + 保留最近 7 份 + 每季度做一次恢复演练（恢复到临时卷、起临时容器核对 health 与员工数）。

## 5. 健康检查

1. 容器健康：`docker compose ps` 的 STATUS；镜像与 compose 均内置 healthcheck（30s 间隔探 `/api/health`，连续 3 次失败标 unhealthy）。
2. 接口健康：`curl http://127.0.0.1:8801/api/health` 返回 `{"ok": true, "version": ..., "employees": N}`；该端点免 API Key，供探活使用。
3. 日志：`docker compose logs -f staffos`（已配轮转，单文件 10MB × 3）。
4. unhealthy 处置：先看日志尾部 → `docker compose restart staffos` → 仍失败按 §6 回滚到上一 tag，不要直接删卷。

## 6. 升级与回滚

升级（先备份，再换 tag）：

```bash
docker build -t staffos:<新版本> .
STAFFOS_IMAGE_TAG=<新版本> docker compose up -d
curl http://127.0.0.1:8801/api/health   # version 应为新版本
```

回滚（镜像层）：

```bash
STAFFOS_IMAGE_TAG=<上一版本> docker compose up -d
```

回滚（存储层）：SQLite 路径异常时可切回 JSON 路径，先停机备份卷，再：

```bash
STAFFOS_STORE=json docker compose up -d
```

注意：存储结构变更的版本，升级前必须确认该版版本文档（`docs/versions/`）写明数据兼容与回滚方式；不兼容时回滚需同时恢复升级前备份。

## 7. 安全注意

1. 默认只绑本机；对外提供服务时置于反向代理之后（TLS、限流、访问日志），并设置 `STAFFOS_API_KEY`。
2. 容器以非 root（uid 10001）运行，只读根文件系统，`cap_drop: ALL`，`no-new-privileges`。
3. `.env` 权限设为仅部署用户可读（`chmod 600 .env`）；密钥不进镜像、不进仓库、不进日志。
4. LLM 出站默认拒绝：只有精确主机白名单内的端点会被请求；内网部署不填 LLM 变量即完全离线运行（检索式草拟）。

## 8. 验收清单（首次部署逐项核对）

1. `docker compose up -d --build` 成功，`docker compose ps` 为 healthy。
2. `curl /api/health` 返回 ok 与正确 version。
3. 浏览器打开首页，雇佣一名客服员工、上岗考试通过、派活产出带引用草稿、审批交付。
4. 尝试越权工具（如动钱类）被网关拦截且审计有记录。
5. `docker compose restart` 后员工与任务数据仍在（卷持久化）。
6. 按 §4 做一次备份并恢复到临时环境，health 与员工数一致。
7. 设置 `STAFFOS_API_KEY` 后，无 key 请求 `/api/employees` 返回 401，带 key 正常。

## 9. 已知限制

1. 单容器单进程，适合单机私有化；多副本/高可用待 PostgreSQL+Redis 阶段（见技术选型 ADR-0006）。
2. 构建上下文已由 `.dockerignore` 排除 `.venv/`、`frontend-app/node_modules/`、`frontend-app/dist/`（dist 在镜像内重新构建）。
3. React 前端构建产物尚未由镜像托管（见 §2 说明）。
