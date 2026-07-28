FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN pip install --no-cache-dir uv==0.8.22

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
COPY docs/assets ./docs/assets

RUN uv sync --locked --no-dev

ENV POLICYLINEAGE_CATALOG_MODE=demo \
    POLICYLINEAGE_WRITEBACK_ENABLED=false \
    POLICYLINEAGE_AUDIT_DB=/tmp/policylineage-audit.db

EXPOSE 8000

CMD ["uv", "run", "uvicorn", "policylineage.api:app", "--host", "0.0.0.0", "--port", "8000"]
