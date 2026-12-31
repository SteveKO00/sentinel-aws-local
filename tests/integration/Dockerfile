FROM python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e AS base
RUN apk upgrade --no-cache

FROM base AS build
COPY tests/integration/requirements.lock /tmp/requirements.lock
# Only wheels listed in the lock may be fetched. Resolve the full dependency
# graph offline, including requested extras. Leave wheels in the build stage.
RUN python -m venv /opt/venv && \
    /opt/venv/bin/python -m pip download --no-cache-dir --only-binary=:all: --no-deps \
        --dest /tmp/tools pip==26.3.1 setuptools==84.2.1 && \
    /opt/venv/bin/python -m pip install --no-index --no-cache-dir --upgrade /tmp/tools/*.whl && \
    /opt/venv/bin/python -m pip download --no-cache-dir --only-binary=:all: --no-deps \
        --dest /tmp/wheels -r /tmp/requirements.lock && \
    sha256sum /tmp/tools/*.whl /tmp/wheels/*.whl
RUN --network=none /opt/venv/bin/python -m pip install --no-cache-dir --no-index \
        --find-links=/tmp/wheels --no-build-isolation -r /tmp/requirements.lock && \
    /opt/venv/bin/python -m pip check && \
    /opt/venv/bin/python -m pip uninstall -y setuptools pip

FROM base AS runtime
# Keep test dependencies, not packaging tools or their vendored libraries.
RUN python -m pip uninstall -y setuptools pip && rm -rf /usr/local/lib/python3.13/ensurepip
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=build /opt/venv /opt/venv
COPY tests/integration /tests
WORKDIR /tests
USER 10001:10001
# One-shot tools: verify installed imports and test source availability.
HEALTHCHECK --interval=30s --timeout=10s --retries=3 CMD ["python", "-c", "import boto3, jwt, pytest, pathlib; assert pathlib.Path('/tests/test_local.py').is_file(); assert pathlib.Path('/tests/bootstrap.py').is_file()"]
