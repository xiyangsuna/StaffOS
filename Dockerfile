# StaffOS 私有化部署镜像（v0.19，前端入口统一 2026-12-28）
# 单容器：FastAPI 后端 8801 同源托管新 React 前端构建产物与 /api。
# 构建：docker build -t staffos:latest .
# 运行见 docker-compose.yml 与 docs/deployment.md。

# ---- 阶段 1：构建 React 前端（frontend-app/dist）----
FROM node:22-alpine AS frontend-build
WORKDIR /build
# 先拷锁文件装依赖，利用层缓存；依赖变更才重装
COPY frontend-app/package.json frontend-app/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend-app/ ./
RUN npm run build

# ---- 阶段 2：后端运行镜像（不含 node_modules 与旧单页 frontend/）----
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 先装依赖，利用层缓存；requirements 变更才重装
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

# 只拷运行所需：后端、React 构建产物、版本号（main.py 启动时读 VERSION）
COPY backend/app backend/app
COPY --from=frontend-build /build/dist frontend-app/dist
COPY VERSION VERSION

# 状态数据（data/state.json 与 data/staffos.db）落命名卷，非 root 运行
RUN mkdir -p /app/data && useradd --create-home --uid 10001 staffos \
    && chown -R staffos:staffos /app
USER staffos
VOLUME ["/app/data"]

EXPOSE 8801

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8801/api/health', timeout=4)" || exit 1

CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8801"]
