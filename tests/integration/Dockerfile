FROM python:3.13-alpine
RUN apk upgrade --no-cache && pip install --no-cache-dir boto3==1.43.18 "urllib3>=2.8.0,<3" "PyJWT>=2.14.0,<3" pytest==9.0.2
COPY tests/integration /tests
WORKDIR /tests
ENV PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
