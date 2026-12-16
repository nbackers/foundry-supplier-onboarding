# Orchestrator worker image (optional Container Apps job). Build from the repository root:
#   docker build -t contoso-onboarding-orchestrator .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY agents ./agents
COPY knowledge ./knowledge
COPY data ./data
RUN pip install ".[foundry,cosmos,telemetry]" && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER 10001
CMD ["python", "-m", "onboarding", "worker", "--store", "cosmos"]