# Ingestion API — Step 1

Run from this directory (Python 3.12 or 3.13):

```sh
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
ruff check .
ruff format --check .
pytest -q --cov=ingestion_api --cov-report=term-missing
bandit -r src
docker build -t sentinel-ingestion-api:dev .
```

Configuration is injected at runtime; no AWS account or real credentials are needed.

| Variable | Requirement |
|---|---|
| APP_ENV | local (default) or ci; production deliberately unsupported |
| AWS_ENDPOINT_URL | Explicit http(s)://localhost, 127.0.0.1, [::1] or aws-emulator with port |
| SQS_QUEUE_URL | Queue URL with identical origin and nonempty path |
| EMULATOR_ACCESS_KEY_ID, EMULATOR_SECRET_ACCESS_KEY | Explicit dummy credentials; never use real AWS keys |
| AWS_REGION | defaults to us-east-1 |
| JWT_SECRET | Random secret at least 32 UTF-8 bytes; inject externally |
| JWT_ISSUER, JWT_AUDIENCE | Expected local issuer and audience |

Start with `uvicorn ingestion_api.main:create_app --factory --port 8080 --no-access-log` after configuring an existing emulator queue (provisioning is Step 3). Unit tests use a mock; no emulator needed. Docker build context is this directory; run with `--read-only --cap-drop=ALL --security-opt=no-new-privileges` and runtime environment injection. Do not expose the local HTTP endpoint publicly. TLS termination and outbound network isolation are deferred to infrastructure.

JWT HS256 is local-only; an externally issued token must have exp, iss, aud, sub, and sub must equal event.source. One process, 60 authenticated attempts per identity per rolling minute, bounded identity table; rejected authenticated events consume quota. Both request and canonical SQS message are capped at 128 KiB. Event IDs are opaque strings, schema_version is the string "1", timestamp requires an explicit timezone. Duplicate JSON object keys and nonfinite numbers are rejected. SQS retries are disabled at SDK level; caller retries with the same event ID after 503, since enqueue outcome may be ambiguous. Worker owns deduplication. JSON is sorted/compact ASCII for deterministic serialization within this service, not RFC 8785 or a cryptographic signature. No event body or JWT logging. No production auth or network boundary enforcement claimed.

Only the trusted local token issuer and API should know the HS256 secret; do not share it with clients. The payload uses ordinary Python JSON number parsing (not decimal-preserving); producers should encode exact monetary amounts as strings. Queue URL paths support standard queues, not FIFO names. Endpoint allowlisting is not a substitute for network egress controls, DNS integrity or TLS; unauthenticated connection/slow-client limits belong at the gateway. Base image digest, transitive dependency lock and complete image/security scans remain to be verified before release. The OpenAPI file uses JSON syntax (valid YAML 1.2) and is checked against the runtime OpenAPI document by tests.
