# StaffOS 私有化部署镜像（v0.19）
# 单容器：FastAPI 后端同源托管前端（frontend/index.html）与 /api。
# 构建：docker build -t staffos:latest .
# 运行见 docker-compose.yml 与 docs/deployment.md。
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 先装依赖，利用层缓存；requirements 变更才重装
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

# 只拷运行所需：后端、前端静态页、版本号（main.py 启动时读 VERSION）
COPY backend/app backend/app
COPY frontend frontend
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
