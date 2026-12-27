# Threat model — local execution-flight-recorder

Scope: ADR-001, two services, isolated emulator. Not a production security certification.

| Threat | Control | Evidence / remaining limitation |
|---|---|---|
| Spoofed producer | JWT HS256, issuer/audience/expiry/source binding, TLS | Unit and E2E; production OIDC deferred |
| Tampering | Canonical bytes, SHA-256, conditional reservation/archive | Duplicate/conflict/recovery tests; not immutable or signed evidence |
| Secret leakage | Generated local secrets, private mounts, redacted scans | Gitleaks/Trivy candidate; never upload state or plans |
| Excess permissions | Exact policy allowlist and scoped resources | OPA candidate; emulator not proof of runtime IAM enforcement |
| Public storage | Four S3 public access flags | Actual Terraform plan gate candidate |
| Accidental AWS calls | Explicit endpoints, account guard, internal network | IPv4 probe passed; not universal egress proof |
| Resource exhaustion | Request limit, bounded relay, retry/DLQ | Local only; production load and distributed limits deferred |
| Supply chain | Signed emulator RPM, pinned actions/scanner, SBOM | Base digests and Python versions pinned. Wheel hashes and OS package reproducibility pending. Terraform image gate failed, see STATE.md |
| Restart/data loss | Disposable local state | Verified restart clears S3/DDB/SQS; production backup and DR deferred |

Trust boundaries: client -> local HTTPS API -> SQS -> worker -> S3/DDB; CI/build network separate from isolated runtime. Host relay forwards encrypted bytes only. No AWS account, no main deployment.

## ADR-002 — Approved controls pending runtime verification

See [ADR-002](adr/ADR-002.md). Test session expiry and role separation, key unavailability, delayed logging, DLQ replay and reconciliation. Keep provisioning credentials out of applications. Record results in [STATE](STATE.md) before claiming coverage.
