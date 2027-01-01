FROM python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e AS base
RUN apk upgrade --no-cache

FROM base AS build
WORKDIR /build
COPY pyproject.toml ./
COPY src/ ./src/
COPY requirements.lock /tmp/requirements.lock
COPY requirements-build.lock /tmp/requirements-build.lock
# Only wheels listed in the lock may be fetched. Resolve the full dependency
# graph offline, including requested extras. Leave wheels in the build stage.
RUN python -m venv /opt/venv && \
    /opt/venv/bin/python -m pip download --no-cache-dir --only-binary=:all: --no-deps \
        --require-hashes --dest /tmp/tools -r /tmp/requirements-build.lock && \
    /opt/venv/bin/python -m pip install --no-index --no-cache-dir --force-reinstall --require-hashes --only-binary=:all: --find-links=/tmp/tools -r /tmp/requirements-build.lock && \
    /opt/venv/bin/python -m pip download --no-cache-dir --only-binary=:all: --no-deps \
        --require-hashes --dest /tmp/wheels -r /tmp/requirements.lock && \
    sha256sum /tmp/tools/*.whl /tmp/wheels/*.whl
RUN --network=none /opt/venv/bin/python -m pip install --no-cache-dir --no-index \
        --find-links=/tmp/wheels --require-hashes --only-binary=:all: -r /tmp/requirements.lock && \
    /opt/venv/bin/python -m pip install --no-index --no-deps --no-build-isolation . && \
    /opt/venv/bin/python -m pip install --dry-run --no-index --no-build-isolation . && \
    /opt/venv/bin/python -m pip check && \
    /opt/venv/bin/python -m pip uninstall -y setuptools pip

FROM base AS runtime
# Remove build tooling from the runtime, including bundled ensurepip wheels.
RUN python -m pip uninstall -y setuptools pip && rm -rf /usr/local/lib/python3.13/ensurepip
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
USER 10001:10001
EXPOSE 8080
CMD ["uvicorn", "ingestion_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--workers", "1"]
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 CMD ["python", "-c", "import ssl, urllib.request; ctx=ssl.create_default_context(cafile='/runtime/api.crt'); opener=urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx)); r=opener.open('https://127.0.0.1:8080/openapi.json', timeout=3); raise SystemExit(0 if r.status == 200 else 1)"]
