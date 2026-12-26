# Evidence Worker — Step 2

Independent service; no HTTP listener. Run from this directory with Python 3.13:
```sh
pip install -e '.[dev]'
ruff check .
ruff format --check .
pytest -q --cov=evidence_worker
bandit -r src
docker build -t sentinel-evidence-worker:dev .
```

Runtime config: APP_ENV local/ci, AWS_ENDPOINT_URL explicit localhost/127.0.0.1/[::1]/aws-emulator with port, SQS_QUEUE_URL same origin, EVIDENCE_BUCKET, EVIDENCE_TABLE, EMULATOR_ACCESS_KEY_ID and EMULATOR_SECRET_ACCESS_KEY (dummy values injected externally), AWS_REGION optional. Run python -m evidence_worker only against a provisioned local emulator. No real AWS credentials. Network isolation is Step 3.

DynamoDB table uses source (S) partition key and event_id (S) sort key. Records contain sha256, s3_key and state. Reserve with conditional PutItem; consistent read on duplicate; reject differing hash/key. S3 key evidence/v1/<SHA256(canonical JSON array [source,event_id])>.json, conditional PutObject IfNoneMatch=*; verify bytes and SHA-256 via GetObject before conditional completion. Completed duplicates verify archive before ACK; never repair a missing completed archive automatically. No deletion of evidence. Same identity/different event is a conflict. A failed or ambiguous write is retried through SQS, never overwritten. Same-hash concurrent workers are safe under AWS conditional-write semantics. No transaction or exactly-once guarantee.

Canonical JSON matches ingestion's sorted ASCII compact serialization (not RFC 8785); bundled contract snapshot must match repository contract in tests. Limit 128 KiB. Poll one message, 20s long polling, 120s initial visibility, bounded exponential retry visibility 5–900s. SDK attempts one, explicit timeouts. Visibility is not a lease guarantee; conditional writes protect against overlapping deliveries. Permanent invalid/conflict messages are not deleted; SQS redrive policy and real DLQ are Step 3. Graceful stop finishes current poll/message. Logs omit event content, credentials and exception details.

Integration requires emulator support for S3 IfNoneMatch, read-after-write, DynamoDB conditions and consistent reads, and SQS visibility/redrive. If unsupported, fail closed rather than weaken the condition. IAM enforcement, network isolation, and E2E are not proven by unit tests.
