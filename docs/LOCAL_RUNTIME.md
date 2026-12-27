# Step 3 local runtime (candidate)
Pinned AWS Emulator 1.0.1400 RPM from AWS, signed package verification; no official prebuilt image. See AWS Docker, CLI and versioning docs. Emulator is in-memory, restart destroys all resources; no persistence guarantee. Auth stays on, TLS CA copied for each run, telemetry off. Runtime IAM users and provisioner separate; policies are declared, not proof of enforcement. No AWS account.

Run from repo root on Docker Linux as a non-root user with Docker Compose, Python 3 and OpenSSL:

```sh
sh scripts/local-up.sh
python3 scripts/check-ingress.py
docker compose run --rm --user "$(id -u):$(id -g)" integration python -m pytest -q /tests/test_local.py
sh scripts/local-down.sh
```

The ingress API uses HTTPS at `https://127.0.0.1:8080`. Trust the generated `.local/api.crt` explicitly (e.g. `curl --cacert .local/api.crt https://127.0.0.1:8080/openapi.json`); never disable verification. The local self-signed leaf expires after one day; use a fresh runtime. The private key is generated with mode 0600 under ignored `.local-tls/`, mounted read-only only into ingestion, which runs with the non-root host UID/GID. Use `local-up.sh` to start; do not recreate the ingestion container without the same UID/GID. The emulator uses its separate CA. Use a fresh run (down first); never reuse local Terraform state after emulator restart. Only API port 8080 is mapped to host loopback, on emulator network namespace; emulator binds loopback 9297 and is not published. Shared namespace is a deliberate TLS compatibility choice, not service-to-service network isolation; internal bridge prevents external routing, to be verified in CI. Build phase downloads packages/providers; runtime phase isolated. Do not use production credentials. Generated files under .local are sensitive and ignored. No production deployment.

Candidate verification includes Terraform fmt/validate/apply, real service E2E, duplicate/conflict/DLQ, and route check. Run 51989380839 demonstrated provisioning, duplicate/conflict/DLQ, recovery, S3 conditional overwrite rejection and IPv4 route/read-only mount checks. Host ingress HTTPS and certificate rejection are new candidate checks; no acceptance until CI passes. If any gate fails, record blocker and do not mark Done. No security enforcement claim.

Local provider compatibility candidate: 6.22.0 (upstream issue #56); newer providers use S3 Control tagging endpoints that the emulator cannot resolve. Terraform validate and apply passed run 51989380839; persistence behavior is documented upstream as in-memory; CI now includes `sh scripts/check-persistence.sh` after E2E to verify loss of S3/DynamoDB/SQS resources after restart. This destructive check is only for a disposable fresh runtime, and must be followed by cleanup. Result pending. No change to production or security requirements.
