# Contoso supplier data MCP server. Build from the repository root:
#   docker build -f mcp_server/Dockerfile -t contoso-supplier-mcp .
FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MCP_HOST=0.0.0.0 \
    PORT=8080

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY mcp_server ./mcp_server
RUN pip install ".[mcp]" && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

USER 10001
EXPOSE 8080
CMD ["python", "-m", "mcp_server.server"]
