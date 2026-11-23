# ECN 影响雷达｜后端 + 智能体 + MCP server 镜像
# 红线：仅工厂内网部署；本镜像不内置任何真实密钥，JWT_SECRET / DB_URL 由运行环境注入。
# MCP server 以 stdio 由后端进程拉起，故必须与后端同镜像、共用 Python 解释器。
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai

WORKDIR /app

# 先装依赖（利用层缓存）：固定版本区间来自 pyproject.toml，不下载任何模型权重
COPY pyproject.toml ./
RUN pip install --no-cache-dir \
    "fastapi>=0.115" "uvicorn[standard]>=0.30" "sqlalchemy>=2.0" "pymysql>=1.1" \
    "cryptography>=43" "PyJWT>=2.9" "bcrypt>=4.2" "pydantic-settings>=2.5" \
    "python-multipart>=0.0.12" "httpx>=0.27" "chromadb>=1.5.9" \
    "langchain>=1.5.0" "langgraph>=1.2.0" "langchain-mcp-adapters>=0.3.2" \
    "mcp>=1.30.0" "langchain-ollama>=1.1.0"

# 业务代码与设计文档（docs 内建演示数据脚本在初始化容器中使用）
# 规范文档收在 harness specs/；SQL 落到容器 /app/db_schema.sql 根目录，容器内布局不变
COPY backend/ ./backend/
COPY agent/ ./agent/
COPY mcp_server/ ./mcp_server/
COPY docs/ ./docs/
COPY .workbuddy/specs/db_schema.sql ./

# 运行期数据目录（Chroma 向量），由卷挂载覆盖
RUN mkdir -p /app/data/chroma

# 非 root 运行（工厂内网最小权限）
RUN useradd --create-home --shell /bin/bash appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# 应用工厂在 backend/app/main.py：用 --app-dir 指定包根，host 0.0.0.0 仅监听容器内，
# 对外只经 docker-compose 的 127.0.0.1 绑定暴露（见 docker-compose.yml）。
CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
