# Step 3 local runtime (verified local baseline)
Pinned AWS Emulator 1.0.1400 RPM from AWS, signed package verification; no official prebuilt image. See AWS Docker, CLI and versioning docs. Emulator is in-memory, restart destroys all resources; no persistence guarantee. Auth stays on, TLS CA copied for each run, telemetry off. Runtime IAM users and provisioner separate; policies are declared, not proof of enforcement. No AWS account.

Run from repo root on Docker Linux as a non-root user with Docker Compose, Python 3 and OpenSSL:

```sh
sh scripts/local-up.sh
python3 scripts/check-ingress.py
docker compose run --rm --user "$(id -u):$(id -g)" integration python -m pytest -q /tests/test_local.py
sh scripts/local-down.sh
```

The ingress API uses HTTPS at `https://127.0.0.1:8080`. Trust the generated `.local/api.crt` explicitly (e.g. `curl --cacert .local/api.crt https://127.0.0.1:8080/openapi.json`); never disable verification. The local self-signed leaf expires after one day; use a fresh runtime. The private key is generated with mode 0600 under ignored `.local-tls/`, mounted read-only only into ingestion, which runs with the non-root host UID/GID. Use `local-up.sh` to start; do not recreate the ingestion container without the same UID/GID. The emulator uses its separate CA. Use a fresh run (down first); never reuse local Terraform state after emulator restart. Only API port 8080 is exposed to the host loopback through a host-side TCP passthrough started/stopped by local scripts. Docker's internal bridge stays internal and has no published ports. The relay forwards opaque TLS bytes to the inspected bridge IPv4 address, never terminates TLS, binds only 127.0.0.1:8080, and has bounded connections. It is local tooling, not an application service. Emulator binds loopback 9297 within the shared namespace and is not exposed. Linux Docker host access to the internal bridge is required. Shared namespace is a deliberate TLS compatibility choice, not service-to-service network isolation; internal bridge blocks external routing in the tested IPv4 probe. Build phase downloads packages/providers; runtime phase isolated. Do not use production credentials. Generated files under .local are sensitive and ignored. No production deployment.

Verification includes Terraform fmt/validate/apply, real service E2E, duplicate/conflict/DLQ, and route check. Run 51989380839 demonstrated provisioning, duplicate/conflict/DLQ, recovery, S3 conditional overwrite rejection and IPv4 route/read-only mount checks. Run 52050467855 built/provisioned successfully but host connection was refused: no Docker port published on the internal bridge. Run 52051152556 verified the loopback passthrough, host HTTPS/certificate/plaintext rejection, seven integration tests and restart probes. If any gate fails, record blocker and do not mark Done. No security enforcement claim.

Verified local provider compatibility pin: 6.22.0 (upstream issue #56); newer providers use S3 Control tagging endpoints that the emulator cannot resolve. Terraform validate and apply passed run 51989380839; persistence behavior is documented upstream as in-memory; CI now includes `sh scripts/check-persistence.sh` after E2E to verify loss of S3/DynamoDB/SQS resources after restart. This destructive check is only for a disposable fresh runtime, and must be followed by cleanup. Run 52051152556 confirmed restart clears S3, DynamoDB and SQS. No change to production or security requirements.

Acceptance: https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52051152556 (source 2e0777d1d50b1434c5ebd5091d2768a7da15eea9). Local only; no IAM enforcement or production readiness claim.
