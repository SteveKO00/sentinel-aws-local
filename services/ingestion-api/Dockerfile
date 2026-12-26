FROM python:3.13-alpine AS base
RUN apk upgrade --no-cache && python -m pip install --no-cache-dir --upgrade pip "setuptools>=78.1.1"

FROM base AS build
WORKDIR /build
COPY pyproject.toml ./
COPY src/ ./src/
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir --upgrade pip "setuptools>=78.1.1" && /opt/venv/bin/pip install --no-cache-dir . && /opt/venv/bin/pip check && /opt/venv/bin/pip uninstall -y setuptools pip

FROM base AS runtime
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
USER 10001:10001
EXPOSE 8080
CMD ["uvicorn", "ingestion_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--workers", "1"]
