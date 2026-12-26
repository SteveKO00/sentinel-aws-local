FROM python:3.13-alpine AS base
RUN apk upgrade --no-cache

FROM base AS build
WORKDIR /build
COPY pyproject.toml ./
COPY src/ ./src/
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir --upgrade pip "setuptools>=78.1.1" && /opt/venv/bin/pip install --no-cache-dir . && /opt/venv/bin/pip check && /opt/venv/bin/pip uninstall -y setuptools pip

FROM base AS runtime
RUN python -m pip uninstall -y setuptools pip && rm -rf /usr/local/lib/python3.13/ensurepip
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
USER 10001:10001
CMD ["python", "-m", "evidence_worker"]
