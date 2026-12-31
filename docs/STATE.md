# Project State
Ngày cập nhật: 2026-12-27
ADR-001: APPROVED. [ADR-002](adr/ADR-002.md): APPROVED ngày 27/12/2026, triển khai có điều kiện trên dev.
Repository: SteveKO00/sentinel-aws-local; branch dev; main chỉ merge PR sau MVP và phê duyệt.

## Bàn giao ngày 27/12/2026

Chủ dự án đã duyệt phương án triển khai từng phần. Tiếp tục [Bước 4](TASKS.md) từ P0. Xem [README](../README.md) để phân biệt sơ đồ hiện tại với mục tiêu. Những ghi chú chờ duyệt ADR-002 trong nhật ký cũ đã hết hiệu lực.

## Trạng thái
- [x] Chốt execution-flight-recorder, hai microservices.
- [x] Agent memory bootstrap trên dev, commit f8b6ed813d0a4a46c9dff31845f19de7c9ff79ab.
- [x] Bước 1 — đã triển khai ingestion-api và hai event contract; unit/contract tests đạt.
- [x] Bước 1 — DONE: toàn bộ 8 quality gates đạt trong Actions run 51888678227.
- [x] Bước 2 — DONE: 8/8 quality gates passed, Actions run 51891354052.
- [x] Bước 3 — DONE; acceptance run 52051152556.
- [ ] Bước 4 — đang triển khai; xem nhật ký CI mới nhất bên dưới.

GitHub API đã đọc bốn tài liệu từ dev; commit bootstrap/ref đã xác minh. Git CLI DNS lỗi ở lượt bootstrap; dùng GitHub API để đồng bộ tree/commit trên dev, không force push. Không sửa main.

## Quyết định
- Monorepo hai service độc lập: ingestion-api, evidence-worker.
- HTTP JWT → SQS → worker → S3 + DynamoDB; DLQ; at-least-once, eventual consistency.
- POST /v1/events, 202 sau SQS ACK, versioned schema; local 60 request/phút/client.
- Idempotency source + event_id; SHA-256, deterministic key, PENDING/COMPLETED, conflict nếu ID trùng khác hash. Worker đã triển khai và được kiểm chứng ở Bước 2.
- SigV4, IAM least privilege, OPA, non-root; local-first không AWS thật.
- aws/aws-emulator, Terraform, Docker Compose, GitHub Actions; production EKS/AWS managed.

## Bước 1 — Phạm vi và lựa chọn triển khai
- services/ingestion-api/: FastAPI, Pydantic, boto3, PyJWT, config fail-closed, unit tests, README, Dockerfile multi-stage non-root, .dockerignore. Không worker/infra/CI.
- contracts/event-v1.schema.json (Draft 2020-12), contracts/openapi.yaml (OpenAPI 3.1, JSON syntax hợp lệ YAML 1.2), test đối chiếu runtime.
- JWT HS256 local-only, secret tối thiểu 32 bytes, chỉ issuer/API biết secret; exp/iss/aud/sub bắt buộc, audience chính xác, sub = source. Production OIDC chưa triển khai.
- Event IDs dạng chuỗi ASCII 1–128, schema_version chuỗi "1", timestamp có timezone; payload JSON object. Giới hạn body và SQS message 128 KiB; từ chối duplicate key/nonfinite. Canonical JSON compact ASCII sorted keys (không RFC 8785; số thập phân cần chính xác nên gửi dạng chuỗi).
- Sliding window 60/phút/identity, bộ nhớ giới hạn 10.000 identities, 1 process; authenticated invalid events vẫn tính quota. Gateway/global/unauthenticated limits deferred.
- APP_ENV local/ci; AWS_ENDPOINT_URL explicit http(s) với port, host allowlist loopback hoặc aws-emulator; SQS_QUEUE_URL cùng origin, standard queue path. Credential giả riêng EMULATOR_* được inject, không ambient credential chain; AWS-style AKIA/ASIA bị từ chối; proxy tắt; SigV4. Network isolation/DNS/TLS chưa kiểm chứng.
- SQS SendMessage, connect/read timeout 2/5s, SDK total attempts 1; 202 chỉ khi HTTP 200 + MessageId. 503 nếu lỗi/ACK thiếu; caller retry cùng event ID, outcome có thể bất định. Dedupe thuộc worker.

## Verification (thực tế, Python 3.13.5; Python 3.12 chưa kiểm chứng)
| Kiểm tra | Kết quả |
|---|---|
| python -m pytest -q --cov=ingestion_api --cov-report=term-missing | 43 passed, 98% line coverage, exit 0; Mock, Botocore Stubber, wire interception, socket connect blocked; không gọi AWS thật |
| Contract | JSON Schema check và đối chiếu YAML/JSON OpenAPI runtime nằm trong 43 tests |
| python -m compileall -q src tests | exit 0 |
| python -m pip wheel --no-deps --no-build-isolation . | exit 0; wheel build thành công |
| Ruff lint/format | NOT RUN: module/binary không có, pip không tìm được bản cài |
| Bandit | NOT RUN: module/binary không có, pip không tìm được bản cài |
| Docker build, Trivy, Gitleaks | NOT RUN: công cụ không có |
| Emulator integration/IAM | NOT RUN: deferred Bước 3/4 |

Không đánh dấu Done khi chưa đạt lint/format và các kiểm tra còn lại. Không tuyên bố security gate đã pass.

## Risks / blockers
| ID | Rủi ro | Hành động |
|---|---|---|
| R01 | Git CLI DNS lỗi ở bootstrap | Dùng API; xác minh SHA/ref dev; không force push |
| R02 | Chưa pin/kiểm chứng emulator SQS/S3/DynamoDB/Terraform/DLQ/persistence | Bước 3 smoke test, ghi API thiếu |
| R03 | Emulator không chứng minh IAM/Object Lock | OPA bước 4; AWS thật riêng khi duyệt |
| R04 | Gọi nhầm AWS/ambient credentials | Endpoint fail closed, credential giả, unit negative test đã có; egress isolation bước 3 |
| R05 | S3/DynamoDB không atomic, duplicate/crash/race | Bước 2 recovery, conditional updates, conflict |
| R06 | Hash không tamper-proof | Không tuyên bố bất biến; Object Lock production |
| R07 | JWT local HS256/limits/canonicalization cần kiểm chứng production và đồng nhất worker | Giữ assumptions ở README; bước 2 review serialization; OIDC production sau |
| R08 | In-memory limiter không đồng nhất replica | Local một instance, production gateway/WAF |
| R09 | Thiếu Ruff/Bandit/Docker/scan tools; transitive dependencies và image digest chưa khóa | Chạy lint/format, bandit, image build/scan trên máy có tool; fix và ghi kết quả trước Done/release |

## Next action
Bước 1–3 DONE; Bước 4 đã được giao, triển khai trên dev. Không merge main.

## Regression re-verification — 2026-12-26
- Source/contract snapshot: 866b97f23e92d1829d6cd0c3291ff89be2566ef6; 11/11 local Git blob SHAs matched dev tree.
- `python -m pytest -q --cov=ingestion_api`: 43 passed in 3.08s, 98% line coverage, exit 0.
- `python -m compileall -q src tests` and `python -m pip wheel --no-deps --no-build-isolation .`: exit 0.
- Ruff/Bandit unavailable; installation attempt failed at Ruff (no matching distribution). Docker/Trivy/Gitleaks executables absent. Git CLI DNS still fails. No new scan or image build result.
- Step 1 remains pending verification; Step 2 explicitly paused at user's direction. No worker, infrastructure, CI or main changes. Next: run the outstanding checks on a network-enabled development host, remediate findings and record evidence; no gate waiver.

## Step 1 verification workflow
- User approved early, isolated CI for Step 1 only. Workflow `.github/workflows/step1-verification.yml` on dev, read-only token, no AWS or deployment. Runs Ruff, pytest, Bandit, Docker build and Trivy image scan. Results pending; no Done claim. Full CI remains Step 4. Worker remains paused.
- Scanner image tag (not digest) and dependency/image pinning remain supply-chain limitations to address before release.

## Step 1 remediation — Actions run 51887008612
- Run 1: install, Ruff lint/format, Bandit (0 findings), Docker build passed. Tests 42 passed / 1 failed (97% coverage); missing JSON Schema date-time format checker. Trivy failed: 53 Debian HIGH + 13 Python HIGH + 1 Python CRITICAL. No gate bypass.
- Added jsonschema[format], patched dependency minimums based on scanner (PyJWT, Starlette, urllib3), upgraded build packaging tools, switched runtime candidate to Alpine to reduce Debian OS exposure, and added non-root/no-network container import smoke test. FastAPI resolver compatibility, Alpine wheels, remaining CVEs and test results must be verified in subsequent Actions run. msgpack finding may be tooling/vendor related; rescan before adding unused runtime dependency. No claim of patched image until evidence.
- Step 1 remains pending; Step 2 paused. No change to main. Dependency ranges and mutable base tags require final locking before release.

## Step 1 remediation — Actions run 51888361065
- Run 2: seven of eight checks passed, including contract/unit tests, lint, Bandit, Docker build and non-root smoke test. Trivy: Alpine 0 HIGH/CRITICAL, Python 1 HIGH (setuptools 70.3.0, CVE-2025-47273), down from 67 findings. No waiver.
- Runtime remediation: remove global pip/setuptools and bundled ensurepip wheels rather than retaining unused build tooling. Pin scanner to digest observed in run 2. Rebuild and rescan required; no Done claim. Worker remains paused.


## Final Step 1 acceptance — 2026-12-26
- DONE on dev; verified source commit d337c59119b0ea2b0b4392d1ee43826ae97bfae0.
- Evidence: https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51888678227 (completed, success).
- All eight checks passed: install, Ruff lint, Ruff format, unit/contract, Bandit, Docker build, container smoke test, Trivy. 43 tests passed, 98% line coverage, one warning; Bandit no issues; Trivy HIGH/CRITICAL gate passed with zero findings in scanned image.
- Historical pending/failure notes above are retained as audit history; superseded by this acceptance. No security gate bypass.
- Remaining release work: full dependency lock and base image digest, secret scanning and full repository CI (Step 4), actual emulator integration and network isolation (Step 3), production IAM verification. These are not claimed as passed by this run.
- Step 2 not implemented; main unchanged.

## Step 2 implementation
- Worker independent; conditional DynamoDB reservation and completion, conditional S3 create and byte/hash verification, delete SQS only after persistence; retry visibility and bounded poll backoff. Same source/event_id different hash rejected. No infrastructure provisioned.
- Design choices: composite DynamoDB key source/event_id, hashed identity S3 key, one-message polling, 120s initial visibility, 5–900s retry visibility, packaged schema snapshot checked against contract. Local endpoint allowlist, explicit credentials, non-root image. Actual emulator conditional semantics and DLQ remain Step 3.
- Isolated Step 2 verification workflow added for requested unit/security verification, not full Step 4. CI results pending; no Done claim.

## Step 2 remediation — Actions run 51890554039
- 25 tests passed, 78% coverage; Bandit no issues; Docker, non-root smoke and Trivy gate passed. Ruff lint failed unused import; Ruff format reported three files. Applied exact formatter diff from CI and removed unused import. Re-run all gates required; Step 2 not Done yet.

## Final Step 2 acceptance — 2026-12-26
- DONE on dev; verified source commit 180242d723ceae4a0a5812b55c026491c0ca9828.
- Evidence: https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51891354052 (completed, success).
- Eight gates passed: install, Ruff lint, Ruff format (7 files), unit/contract tests (25 passed in 0.51s, 77% line coverage), Bandit (no issues), Docker build, non-root smoke test, Trivy (0 HIGH/CRITICAL in scanned image). No gate bypass.
- Coverage is 77%, not 100%; mocks exercise duplicate/conflict/retry/ACK order, not actual emulator concurrency or service enforcement. Real conditional write semantics, DLQ, persistence, network isolation and E2E are Step 3; full CI, secret scanning and release dependency/base-image locking remain Step 4/release work. No claim of production readiness.
- Step 3 not implemented. Main unchanged. Historical pending notes superseded by this acceptance.

## Step 3 candidate implementation
- Upstream README and AWS Docker/CLI/versioning docs checked: release v1.0.1400, HTTPS default, generated run credentials/CA, memory-only state, no prebuilt image. Pin signed RPM; retain auth, disable telemetry. No LocalStack.
- Terraform local resources and least-privilege IAM policies; separate production placeholder. Compose internal bridge and shared network namespace to use certificate-compatible loopback endpoint; only API port published, no emulator port. This is not per-service network segmentation. Credentials/state generated under ignored .local. Isolated runtime, build downloads allowed.
- Dedicated verification workflow added for Step 3 only. Actual package availability, Terraform compatibility, conditional writes, duplicate/DLQ, network isolation and E2E pending. Retry recovery and restart behavior require additional verification. No Done claim, no Step 4 implementation.
- Follow-up: bootstrap gets explicit temporary writable runtime mount; integration tests retain read-only runtime mount. Root Docker context allowlist excludes generated credentials/state. Added PENDING recovery test and direct S3 conditional overwrite rejection. No CI results yet.

## Step 3 remediation — 2026-12-26
- Actions runs 51968353306 and 51968409712 both failed during emulator image build: Amazon Linux preinstalled gnupg2-minimal conflicts with gnupg2. Cleanup passed; E2E skipped. Terraform init appeared in build logs but runtime validation/apply not reached.
- Permit DNF to replace conflicting minimal GnuPG package with full GnuPG; signature verification remains mandatory. New CI required. Step 3 not Done; no Step 4.

## Step 3 remediation — run 51977072203
- DNF conflict resolved. Pinned RPM and detached signature downloaded; GPG reported Good signature with expected fingerprint. Build failed because the VALIDSIG grep had no input file after redirecting GPG status to /tmp/signature.status.
- Corrected status validation to read the actual status file and match the exact signer fingerprint. GPG exit code still mandatory; no bypass. E2E and provisioning not reached. Step 3 remains pending; no Step 4.

## Step 3 remediation — run 51977475562
- All five images built successfully; detached GPG signature and signer check passed; emulator container started and generated CA/credentials. Terraform fmt -check returned exit 3 on main.tf; validate/apply and E2E not reached. Cleanup passed.
- Corrected HCL alignment; enabled fmt diff for actionable diagnostics. Added RPM key import and package signature check in addition to verified detached signature (previous RPM emitted NOKEY warning). Rebuild and full verification pending; no Step 4.

## Step 3 remediation — runs 51978059250 / 51978083981
- Both built all five images; GPG and RPM digests/signatures OK; emulator startup and CA generation passed. Terraform fmt failed (exit 3). Latest run diff contains only worker IAM policy Version spacing. Applied exact formatter diff, no policy changes. Validate/apply and E2E not reached; Step 3 pending.

## Step 3 remediation — run 51978757542
- Five images built; GPG/RPM verification, emulator startup, CA generation, Terraform init/fmt/validate passed. Apply failed opening /runtime/terraform.tfstate (permission denied), before resource provisioning. E2E skipped; cleanup passed.
- Run Terraform apply and integration bootstrap/tests with host UID/GID to match private bind mount ownership. Keep umask 077, state locking, TLS and internal network. Reject root bootstrap. Reverification pending; no Step 4.

## Step 3 remediation — run 51979209657
- Apply reached S3 bucket tagging but failed DNS for account-prefixed S3 Control hostname; E2E skipped. AWS emulator docs explicitly state S3 Control endpoint rules cannot be disabled; upstream issue #56 reports AWS provider 6.22.0 works before 6.23.0 ABAC tagging change. Sources: https://docs.aws.amazon.com/emulator/latest/userguide/point-sdk-to-emulator.html and https://github.com/aws/aws-emulator/issues/56.
- Pin local provider to 6.22.0 as a compatibility experiment; retain account guard, public access block, IAM, TLS, network isolation, state locking and E2E. No production provider change. Reverify all gates; assess older provider security/dependency risk before release. Step 3 remains pending.

## Step 3 remediation — run 51988384573
- Provider 6.22.0: Terraform validate and apply succeeded (9 resources added). Bootstrap then failed with EROFS writing /runtime/api.env; E2E skipped. Prior CLI volume override did not produce an effective writable mount in this run.
- Separate bootstrap service explicitly mounts /runtime read-write; integration service retains read-only mount. Both retain host UID/GID, internal namespace, TLS, capabilities restrictions and no-new-privileges. Add integration assertion of read-only mount via /proc/self/mountinfo. No secrets logged, no gate waiver. Reverification pending; Step 3 not Done.

## Step 3 baseline verification + ingress TLS remediation — 2026-12-27
- Source commit 4f9bc78e0129676d8101fb8519015244d755cc8f, Actions https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51989380839: completed success. Terraform fmt/validate/apply (9 resources), real SQS/S3/DynamoDB E2E, duplicate/conflict/DLQ, PENDING recovery and S3 conditional overwrite rejection, negative IPv4 egress/no default route and integration read-only mount; 4 tests passed (1 pytest cache warning). No IAM enforcement proof.
- Remaining ADR-001 gap: client-to-ingestion was HTTP, even though SDK-to-emulator traffic used HTTPS. New candidate generates a one-day self-signed leaf with localhost and 127.0.0.1 SANs, mode 0600 key in separate ignored directory (mounted read-only only into ingestion), non-root host UID/GID. E2E now uses explicit trust; separate host and internal TLS positive/negative checks, plaintext rejection. No disabled certificate checks, no JWT over HTTP.
- Added a destructive, CI-only restart probe after E2E: stop application containers, restart emulator, refresh local CA and credentials, assert empty S3/DynamoDB/SQS under the emulator account, then clean up stale Terraform state. Pending: run CI on this candidate (including restart probe). Step 3 is not DONE and Step 4 remains blocked. Shared namespace is not service-to-service isolation; only host loopback API intended to be exposed. No production AWS, main or branch-protection changes.

## Step 3 remediation — run 52050467855 (2026-12-27)
- Source ff068cd871460bbc3d5d6c9126e20100bbb8bf24; https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52050467855 completed failure. Build, provisioning and application startup passed. Host TLS test timed out with ConnectionRefusedError; compose ps showed 8080/tcp but no host binding. Integration and restart checks skipped; cleanup passed.
- Docker docs: internal bridge has no default route; host can directly access container IP (https://docs.docker.com/reference/cli/docker/network/create/#network-internal-mode---internal). Candidate: remove ineffective published-port declaration; local scripts start/stop a bounded non-root host-only TCP relay to the inspected internal bridge IP:8080, bind 127.0.0.1 only. TLS stays end-to-end; no key or JWT handling by relay, no additional application container, no external network or emulator exposure. Host Linux only. Retain explicit host certificate and HTTP rejection tests, real E2E/egress and restart checks. Reverification pending; do not declare Done.
- Docs learning index and Step 01/02 retrospective included, Step 04 plan labeled not implemented. Notion update blocked by permission control; no disclosure or sync claim.

## Final Step 3 acceptance — 2026-12-27
- DONE on dev; verified source commit 2e0777d1d50b1434c5ebd5091d2768a7da15eea9, [Actions run 52051152556](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52051152556), completed success.
- Signed emulator 1.0.1400, local provider 6.22.0, Terraform init/fmt/validate/apply (9 resources), bootstrap/start, host HTTPS with untrusted certificate and plaintext rejection, E2E and isolation (7 tests passed, 1 pytest cache warning, 37.49s), restart cleared S3/DynamoDB/SQS, cleanup passed. E2E covers duplicate/conflict/DLQ, PENDING recovery, S3 conditional overwrite, IPv4 egress/no default route, read-only mount, API/emulator TLS trust, ingress key separation.
- Limits: in-memory disposable local state; Linux host-only TLS passthrough, shared namespace, not per-service network segmentation; no proof of IAM enforcement, production durability, or universal egress denial beyond tested IPv4. GPG signer fingerprint pinned; GPG trust warning, Terraform -state deprecation, pytest cache warning and checkout Node20 deprecation recorded for Step 4/release review. Provider 6.22.0 compatibility pin requires security assessment. No real AWS or production deploy. Main untouched by this change.
- Step 4 authorized, next: full CI/security gates, policy tests, dependency pins, SBOM/report and regression. No claim Step 4 passed.

## Step 4 candidate — 2026-12-27
- Added dev-only full workflow with separate service quality, full-history Gitleaks, verified OPA, local plan/public access/inventory gate before apply, materialized IAM exact allowlist gate after apply, E2E, image scans/SBOM, tracked-source filesystem scan, evidence artifact and aggregate gate. No raw plan/state uploaded.
- Tool release SHA256 and action commit pins sourced from GitHub release/ref metadata. Existing Trivy digest retained. Full dependency/base image locking, provider security assessment, scanner findings and branch protection remain open. No pass claim until actual CI completes. Prior Step 3 verification remains available.

## Step 4 remediation — run 52053476300
- Both quality jobs passed (Ruff, Pytest, Bandit); full-history Gitleaks passed. OPA installation checksum passed, but policy loading failed on two syntax errors: infix `or` in a comprehension and `with` inside a function argument. Terraform plan, full E2E, scans and SBOM skipped; aggregate gate failed. Independent Step 3 regression run 52053476166 passed.
- Replace infix disjunction with two incremental helper rules; evaluate policy with input override before counting or checking membership. Preserve exact permission allowlists, all deny conditions and all positive/negative assertions. Reverification pending. No gate waiver.

## Step 4 remediation — run 52055653770
- Both quality jobs, Gitleaks and OPA 6/6 positive/negative tests passed; Terraform fmt/validate passed. Terraform plan failed acquiring the state lock: open terraform.tfstate: permission denied. E2E, image/FS scans, SBOM skipped; aggregate gate failed.
- Plan used the default state path in the root-owned image workdir, unlike the previously verified apply command using /runtime/terraform.tfstate. Explicitly use the same private, host-UID-owned state path for plan and apply. Keep state locking, saved plan, policy gate and restrictive permissions. Reverification pending. No gate waiver.

## Step 4 remediation — run 52061418052
- Source 8cd59559498d393f5087b6e2bd6cc22cd7afbb7c. Quality, full-history Gitleaks, OPA 6/6, Terraform fmt/validate/plan (9 adds), pre-apply policy gate, saved plan apply (9 resources), materialized IAM policy gate, host TLS and integration (7 passed, 1 warning, 37.42s) succeeded. Image scan/SBOM failed before scanner execution: Docker rejected a bare 64-character hexadecimal image ID as an invalid repository name. Filesystem scan and restart probe skipped. Independent regression run 52061418133 passed.
- Resolve actual running container image via docker inspect .Image, or the Compose build tag for removed one-off tools, using docker image inspect .Id. Assert canonical sha256: ID and save by ID, not a mutable tag. Preserve all six image scan targets, HIGH/CRITICAL gate, SBOM generation and full filesystem scan. Reverification pending. No CVE verdict from failed scan.

## Step 4 remediation — run 52067086090
- Quality, Gitleaks, OPA 6/6, Terraform plan/apply 9 resources, TLS and E2E 7/7 (37.63s) passed. Canonical image ID fix worked. Trivy vulnerability scan exited 1 on Terraform image after earlier image scans; partial security evidence artifact 17958259218 uploaded. Filesystem and restart skipped. No aggregate pass.
- Candidate upgrade Terraform 1.12.2 to official release 1.17.3 (exact required_version), upgrade Alpine packages in build. Retain AWS provider 6.22.0 for this isolated experiment because upstream emulator issue #56 remains open for >=6.23.0 S3 Control account-prefixed hostname. Provider binary remediation remains open; no waiver. No emulator or architecture change.
- Make vulnerability scan failure accumulate across all six images and preserve final failing exit; share per-run scanner DB cache; run tracked-source FS scan independently even after image failure. No severity/filter exclusions. Reverification pending. Source: https://github.com/hashicorp/terraform/releases/tag/v1.17.3 and https://github.com/aws/aws-emulator/issues/56.

## Step 4 remediation — run 52072141887
- Terraform 1.17.3 regression 52072141882 passed. Full run 52072141887 passed quality, Gitleaks, OPA 6/6, plan/apply 9 resources, TLS, E2E 7/7 (37.47s). All six image scan groups executed; aggregate image vulnerability gate failed; independent filesystem scan failed, persistence skipped. Evidence artifact 17960918668 uploaded. FS findings include DS-0002 HIGH on Terraform and integration Dockerfiles, SQS encryption AWS-0096 HIGH twice and S3 customer-managed encryption AWS-0132 HIGH; additional findings remain for review.
- Candidate fix: declare numeric non-root default USER 10001:10001 in Terraform and shared integration/bootstrap images after build-time installs. Retain existing explicit host UID/GID runtime override for private mounts, no permission broadening. Upgrade integration Alpine packages and disable bytecode writes. Add CI checks of configured user and actual isolated container uid. No security gate waived. Reverification pending; provider CVEs and emulator encryption/versioning compatibility remain open.

## Step 4 remediation — run 52074993150
- Regression 52074993194 passed; quality, Gitleaks, OPA 6/6, plan/apply 9 resources, non-root default UID checks, TLS and E2E 7/7 (37.53s) passed. DS-0002 no longer reported. Image and FS gates failed; evidence artifact 17961843770 uploaded. Terraform FS findings: AWS-0096 twice, AWS-0132, AWS-0090, AWS-0024, AWS-0025, AWS-0089, AWS-0143 twice. Other Dockerfile LOW findings remain.
- Candidate: explicit sqs_managed_sse_enabled=true on events and DLQ; OPA denies false/missing and tests positive/negative; integration reads SqsManagedSseEnabled for both queues through pinned emulator HTTPS endpoint. No extra resources, KMS permissions, IAM changes, or gate waiver. Configuration API behavior and Trivy compatibility unverified; physical encryption at rest is not proven by an in-memory emulator. Provider CVEs, S3/DynamoDB and other FS findings remain open.

## Step 4 remediation — run 52078062071
- Regression 52078062088 passed. Full run quality, Gitleaks, OPA 9/9, plan/apply 9 resources, non-root UID, TLS and E2E 9/9 (38.56s) passed. Both SQS AWS-0096 findings gone; API-visible SSE-SQS verified, not physical encryption. Image/FS gates failed; artifact 17962788884 uploaded. Terraform FS now 7 findings (1 HIGH, 2 MEDIUM, 4 LOW); Dockerfile HEALTHCHECK findings remain.
- Artifact analysis: Integration and Bootstrap each have 5 HIGH findings (msgpack 1.1.2: CVE-2026-114613, GHSA-6v7p-g79w-8964; setuptools 70.3.0: CVE-2025-47273; urllib3 2.7.0: CVE-2026-97687 and CVE-2026-97689). Candidate: use the same multi-stage venv and packaging-tool removal pattern as both accepted application images; retain pytest/boto3/PyJWT/urllib3 runtime dependencies and non-root. Run pip check before removing packaging tools, remove bundled ensurepip. The actual vulnerable package origin and remediation must be verified by a new scan; no CVE waiver, no claim of zero findings. Terraform Core/provider CVEs and other FS findings remain open.

## Step 4 remediation — run 52084552429
- Regression 52084552363 passed. Full run OPA 9/9, plan/apply 9 resources, E2E 9/9 (37.64s) passed; image/FS gates failed; artifact 17966143279 uploaded. Automation artifact analysis reports five images with zero HIGH/CRITICAL; Terraform remains 60 HIGH and 2 CRITICAL. Seven Terraform configuration findings and Dockerfile HEALTHCHECK findings remain.
- Candidate: enable S3 bucket versioning and DynamoDB PITR, extend exact OPA inventory to ten resources and fail closed on missing/disabled recovery controls. Add positive/negative policy tests and two API-visible integration checks using the existing emulator endpoint and provisioner. No additional runtime IAM permissions. Emulator support is unverified; disposable RAM cannot prove real restoration or durability. No gate waiver. Provider and KMS findings remain open; new CI required.

## Step 4 remediation — run 52086100826
- Regression 52086100833 passed. Full run OPA 12/12, Terraform apply 10 resources, E2E 11/11 (37.60s) passed. Versioning and PITR findings gone; API configuration verified, not durable restoration. Image/FS gates failed; artifact 17966283219. Five Terraform findings (1 HIGH, 4 LOW) and five Dockerfile DS-0026 LOW findings remain.
- Candidate: add real local health probes to five Dockerfiles. API checks trusted HTTPS OpenAPI; worker checks PID1 identity and trusted emulator TLS (not polling progress); emulator checks credential/CA file readiness and loopback listener (not authenticated API); one-shot tools check binary/provider validation or imports/test files, not daemon liveness. CI verifies service healthy status and isolated tool probes. Persistence runs after E2E success even if scans fail; no continue-on-error or weakened aggregate gate. New CI pending; provider CVEs and KMS/logging/IAM findings remain open.

## Step 4 remediation — run 52091453338
- All three independent regression workflows passed (52091453287, 52091453299, 52091453279). Full run OPA 12/12, apply 10 resources, E2E 11/11 (37.62s), service and tool health probes, disposable persistence and evidence upload passed. DS-0026 gone. Image and FS gates still failed; artifact 17969066592. Five Terraform findings remain (KMS, logging, direct IAM user policy). Restart CA file initially missing; bounded retry succeeded.
- Candidate: derive known local ARN strings from fixed account/region and resource names so OPA validates the complete IAM policy and user binding before apply. Preserve the existing exact action/resource allowlist and post-apply check. Add four focused plan policy tests. No new permissions, resources or waiver. Candidate CI pending; this does not resolve direct-user-policy scanner findings or Terraform CVEs.

## Step 4 remediation — run 52093608861
- dev 8aade9c: quality, secrets, OPA 16/16, apply 10 resources and E2E 11/11 passed. Image and filesystem gates failed (artifact 17970515083). AWS-0143 twice, AWS-0132, AWS-0025 and AWS-0089.
- Candidate: one dedicated group per runtime user, exclusive memberships and unchanged policy documents. Check membership and policy before and after apply. Five synthetic extractor checks passed locally (valid, missing, duplicate, extra user, swapped group). Two new Rego tests pending CI. Emulator group support and scan result unverified. No runtime enforcement claim.
- Pin five Dockerfiles to the three base digests resolved by that run. Integration and bootstrap share a Dockerfile. This does not remediate Terraform vulnerabilities. KMS and logging still open.

## Step 4 remediation — run 52101668334
- 1f844dd: Step 1/2/3 passed. Quality and secrets passed, OPA 18/18, Terraform 14 resources, E2E 11/11. Base digests and group membership checks worked. Artifact 17973656009. Image and FS failed. AWS-0143 cleared but AWS-0123 twice (MEDIUM, group MFA) added. AWS-0025, AWS-0089, AWS-0132 remain. Machine credentials cannot satisfy an interactive MFA requirement. No scan waivers or claims of IAM enforcement. Review workload identity design before changing the local credential model.
- Prior artifact 17970515083: only terraform had HIGH/CRITICAL image findings, 5 in CLI and 57 in provider. CLI 1.17.3 includes Go 1.26.11 and x/net 0.62.0. Provider 6.22.0 remains constrained by aws/aws-emulator#56. Keep TLS verification enabled.
- Candidate: pin Python runtime dependencies against CycloneDX from 17970515083 (22 API, 22 worker, 13 integration, exact match excluding own packages), pin build pip/setuptools and CI test versions from passing quality jobs. Version locks only, no wheel hashes. CI pending.

## Step 4 verification — [run 52102439730](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52102439730)
- Last executable change e06e3de930168bb4dc0f826cd0cdbe57367e8bc2. This follow-up is documentation only, excluded by workflow paths. Step 1/2/3 workflows passed, quality and secrets passed, OPA 18/18, Terraform apply 14, E2E 11/11 with one warning, persistence passed.
- Verified six SBOMs and six image reports in artifact 17973339213. Terraform CLI 5 HIGH, AWS provider 55 HIGH and 2 CRITICAL. Other five images zero HIGH/CRITICAL. Filesystem AWS-0025 LOW, AWS-0089 LOW, AWS-0123 MEDIUM twice, AWS-0132 HIGH. Both gates correctly failed. Step 4 remains IN PROGRESS.
- Next: assess patched Terraform binaries compatible with verified emulator TLS and S3 Control. [Identity and storage proposal](STEP04-identity-storage-proposal.md) pending review under AGENTS.md. No change to approved ADR-001, no waiver.

## ADR-002 — 27/12/2026

Đã chốt kiến trúc và cập nhật tài liệu. Baseline mã nguồn vẫn là `e06e3de`, [CI 52102439730](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52102439730). Hai gate Trivy vẫn lỗi. Chưa triển khai STS cho runtime, KMS, access logging hay metrics mới. Giữ hai ứng dụng, không AWS thật. Lượt sau kiểm tra lại dev và CI trước khi tiếp tục.

## P0 discovery candidate — 27/12/2026

- Historical baseline artifact 17973339213 was retrieved as a ZIP reference; prior dependency details were not independently extracted at that time. See verified current artifact 18026565043 below.
- Candidate adds isolated read-only capability discovery for STS GetCallerIdentity, KMS ListKeys, S3 GetBucketLogging and S3 Control ListTagsForResource. Results are sanitized status only; account guard and CA required. API success does not establish AssumeRole, encryption, log delivery or IAM enforcement. Existing security gates unchanged. CI pending; no finding claimed resolved.

## P0 verification — run 52122885079
- Source 90716f6956480925463f94df669955551bbd1335; Step 3 regression 52122885085 passed. OPA 18/18, Terraform 14 resources, E2E 11/11 (37.65s, one warning), TLS, isolation, health, persistence passed. Image and filesystem gates failed; five infrastructure findings unchanged; artifact 17981359793. New scan counts not yet independently extracted.
- Local emulator 1.0.1400: STS GetCallerIdentity, KMS ListKeys, S3 GetBucketLogging API success; S3 Control ListTagsForResource EndpointConnectionError. No evidence yet of role sessions, KMS encryption or log delivery. Provider compatibility remains blocked; no TLS bypass.
- Candidate: separate disposable KMS CreateKey/Encrypt/Decrypt round-trip probe after E2E, using existing isolated provisioner, no changes to Terraform resources or service permissions. Reports only operation status/error code; disposable emulator cleanup removes test key. API errors are discovery evidence, not acceptance; invalid round-trip fails the step. Existing scan gates remain unchanged. CI pending.

## KMS verification — run 52140710342
- Source 493b17bd266e52f01dfa4b71ea52bf110749f68e; regression 52140710322 PASS. OPA 18/18, Terraform 14, E2E 11/11 (37.44s), TLS/isolation/persistence PASS; image and FS gates FAIL, five infrastructure findings unchanged. KMS CreateKey and Encrypt api_success, Decrypt roundtrip_verified on emulator 1.0.1400. S3 Control still EndpointConnectionError.
- Candidate: separate disposable bucket and key, block public access, configure default SSE-KMS with bucket key disabled, read back configuration, put object without explicit encryption header, verify HeadObject encryption/key metadata and GetObject round trip. No change to evidence bucket, Terraform inventory or service IAM. API errors recorded as compatibility evidence, not acceptance; mismatches fail. No physical encryption or IAM enforcement claim. CI pending. Supply chain blocker remains open.

## SSE-KMS verification — run 52142995709
- Source b0b74a9; regression 52142995748 PASS. OPA 18/18, 14 resources, E2E 11/11 (37.49s); both Trivy gates FAIL, five infrastructure findings unchanged. All eight disposable SSE-KMS operations successful, including configuration, metadata and object round-trip. No physical encryption or IAM enforcement claim.
- Candidate: Terraform dedicated rotating KMS key and S3 default SSE-KMS (bucket key disabled); worker only GenerateDataKey/Decrypt on exact key ARN with ViaService and object-prefix encryption context. API unchanged. Account-root key policy delegates to IAM, not runtime wildcard permission. To avoid unknown key ARN in pre-apply IAM, isolated OPA-guarded key-only plan first, then full 16-resource plan requiring key no-op and known ARN; post-apply state checks. New Rego negative tests and E2E metadata check. Candidate CI pending; no finding claimed fixed. Terraform/provider CVEs remain open.

## Evidence SSE-KMS verification — run 52200787713
- Source 1bddb9acb4ca32dcbefab1e588177019110af66b; regression 52200787646 PASS. OPA 24/24; key-only apply 1, full apply 15 (16 total); E2E 11/11 (37.61s, one warning), TLS, health, isolation and persistence passed. AWS-0132 no longer reported; remaining AWS-0025, AWS-0089, AWS-0123 twice. Both Trivy gates remain FAIL; artifact 18012237107. No production IAM enforcement or physical encryption claim.
- Candidate: separate disposable DynamoDB table with distinct KMS key, explicit SSESpecification, DescribeTable ARN/status verification, PutItem/GetItem round-trip. No change to index table, runtime permissions or Terraform inventory. API errors are discovery evidence; metadata or data mismatch fails. No new gate waiver. CI pending; supply chain and STS blockers remain open.

## DynamoDB KMS verification — run 52217881190
- Source a14a9f8; STEP 03 regression 52217881175 PASS. OPA 24/24, 16 resources, E2E 11/11 (37.67s); disposable DynamoDB CreateKey/CreateTable/DescribeTable/PutItem/GetItem all successful. Four FS findings remain; both security gates still open. No syntax error found in reviewed local log.
- Candidate: dedicated rotating index key, explicit DynamoDB SSE and preserved PITR; guarded key-only phase now creates exactly two keys, full 17-resource inventory retains both unchanged. OPA validates distinct local key ARNs and index encryption before/after apply; runtime IAM unchanged (no direct index KMS permissions). Added negative tests and API metadata E2E. Service grant enforcement and real recovery remain unproven; CI pending. No finding claimed resolved.

## DynamoDB KMS regression — runs 52220113356 / 52220113343
- Candidate fec011d: OPA 29/29 and 17 resources apply PASS; E2E test_e2e and test_pending_recovery timed out waiting for COMPLETED, both workflows FAIL. AWS-0025 absent from candidate scan, but change not accepted. Root cause not established; do not infer KMS permission denial from timeout. Restore six Terraform/policy/test files from verified a14a9f8, retaining S3 SSE-KMS. AWS-0025 expected to return; no suppression. Add worker-credential conditional PutItem/UpdateItem/GetItem baseline diagnostic after E2E in disposable CI; no policy expansion, no credentials or payload output. This baseline test does not prove encrypted runtime access. CI pending. Next: isolate encrypted-table worker operations and service grant semantics before retrying encryption.

## Index baseline restoration — runs 52221741773 / 52221741798
- Source 2e2d320: regression PASS, OPA 24/24, 16 resources, E2E 11/11 (37.68s), Worker conditional PutItem/UpdateItem/GetItem roundtrip PASS. Both scan gates FAIL; AWS-0025 returned as expected alongside AWS-0089 and two AWS-0123. Artifact 18019588893. Root cause of encrypted-index regression remains unproven.
- Candidate: disposable CI-only A/B test after baseline E2E and scans, stops both apps, compares exact Worker reserve/read/complete/read operations under provisioner and Worker credentials on the same index before and after UpdateTable SSE-KMS; key policy matches rejected candidate. Verify metadata, capture sanitized per-stage results and grant count only. No runtime permission changes, no Terraform changes, no persistent local mutation; restart destroys disposable state. UpdateTable path differs from CreateTable; report inability to reproduce rather than infer success. Candidate CI pending. No access logging work until regression understood. AWS reference: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/encryption.usagenotes.html

## Encrypted index A/B diagnosis — run 52223528101
- Source baeeef9; regression 52223528107 PASS; OPA 24/24, 16 resources, E2E 11/11 (37.68s). Both scans FAIL; four FS findings unchanged. Artifact 18020548988. A/B output: all provisioner/worker baseline operations verified; encryption metadata and grant listing verified (1 grant); all encrypted provisioner operations verified; encrypted.worker.reserve returned AccessDeniedException. Worker key permissions are the leading causal hypothesis, not yet confirmed at individual action level.
- Candidate: restore dedicated index CMK/Terraform/PITR and exact 17-resource two-phase OPA plan from fec011d; add separate Worker GenerateDataKey/Decrypt statement on index ARN, constrained to DynamoDB us-east-1 and exact table/account encryption context. No grant creation/admin or API permissions. Require both S3 and DynamoDB KMS scopes independently in pre/post-apply OPA; seven targeted negative tests. Replace destructive A/B workflow step with runtime diagnostic against Terraform-created encrypted index, executed even when E2E or scans fail provided provisioning succeeded. Historical A/B script retained. Full E2E and scans remain required. Candidate CI pending; root cause fix and AWS-0025 resolution not yet verified. If emulator cannot satisfy scoped conditions, do not broaden policy or waive gates. AWS references: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/encryption.usagenotes.html and https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/BulkPutItems.Considerations.html

## Supply-chain evidence and isolated remediation — 28/12/2026
- Verified current artifact 18026565043 by extracting its ZIP and all six Trivy image JSON reports. Terraform Core 5 HIGH; AWS provider 55 HIGH/2 CRITICAL; other five images zero HIGH/CRITICAL in this scan. 62 findings, 53 distinct advisory IDs. Core stdlib 4, x/net 1; provider stdlib 30, x/crypto 10, x/net 8, grpc 4, x/mod 2, x/text 2, otel 1. Critical CVE-2026-33186 and CVE-2025-68121. Earlier artifact-specific dependency assertions should not be treated as independently verified; this current artifact was actually extracted.
- Runtime source 8fa3f13, CI 52233987425: OPA 36/36, 17 resources (2+15), E2E 12/12, 37.55s; all eight encrypted-index diagnostic operations verified, regression 52233987469 PASS. AWS-0132 and AWS-0025 absent; remaining AWS-0089 and two AWS-0123. Full MVP gates still FAIL. Emulator authorization and physical encryption are not production evidence.
- Upstream GitHub release checks: Core latest v1.17.3 (Go 1.26.11), provider latest v6.75.0; emulator issue #56 still open. Source candidate builds independently on immutable verified Core 1.17.3 ae1d170d0a48b0b5f70666c43d6d190c9ca49b55 and provider 6.22.0 4ffb84dcf85055333c1875a998300659d760730c with Go 1.27.5 and upgraded modules; x/net v0.64.0 itself requires x/crypto v0.60.0 and x/text v0.44.0; grpc v1.83.2 requires otel v1.44.0. Candidate CI only, no change to default image or runtime policies. Module resolution/build may fail; verify actual build-info, checksums, scan, TLS, OPA, E2E. Local filesystem mirror creates a candidate-specific provider lock; do not distribute as an official upstream binary. Existing gate unchanged; individual candidates retain other binary's findings and should not pass full image gate until combined validated. No security waiver.

## Source remediation results — run 52235968170
- Candidate source b867abd. Core job 161534212733 built Go 1.27.5, passed OPA 36/36, Terraform apply 2+15 resources, E2E 12/12 (37.50s), TLS and encrypted-index runtime diagnostic. Artifact 18026331958 extracted and compared against 18026565043 using (target, package, advisory): 5 original Core findings no longer reported; 57 unchanged provider findings (55 HIGH, 2 CRITICAL); 1 newly reported Core HIGH CVE-2019-19316 for github.com/hashicorp/terraform pseudo-version v0.0.0-20261202125323-ae1d170d0a48+dirty. Total 62 -> 58 (56 HIGH, 2 CRITICAL). HashiCorp advisory says fixed in 0.12.17; candidate source is 1.17.3, likely scanner version attribution issue, not yet accepted; preserve raw finding, no ignore or metadata spoof. https://github.com/hashicorp/terraform/security/advisories/GHSA-4rvg-555h-r626
- Provider job 161534212389 failed before compile: x/net 0.64.0, x/crypto 0.60.0 and x/text 0.44.0 require x/mod 0.42.0 instead of explicitly requested 0.40.0. No provider candidate scan; no claim of remediation. Change only x/mod pin to 0.42.0 (confirmed upstream tag); capture initial commit and Go version even on failure. Repeat independent candidate CI. Baseline/default image unchanged, strict gates unchanged, no promotion. STEP 03 run 52235967997 PASS.

## Source remediation packaging and version attribution — run 52237407006
- Source 0e3eb84: both builds and module resolution PASS; Core job 161538805376 OPA 36/36, 17 resources, E2E 12/12 (37.65s); provider job 161538804962 same OPA/apply, E2E 12/12 (37.71s), both encrypted runtime diagnostics passed. STEP 03 52237407057 PASS. Artifact IDs 18027077578 and 18028645129; scan evidence read from job JSON output. Core image: 1 historical Core HIGH CVE-2019-19316 plus 57 unchanged provider findings. Provider image: 5 unchanged Core HIGH, 57 old provider findings at .terraform/providers, plus 1 CRITICAL CVE-2018-9057 at candidate-mirror. New provider dependency findings absent on candidate binary but runtime identity was not proven; previous compatibility result is provisional because stock provider remained in image.
- Core advisory https://github.com/hashicorp/terraform/security/advisories/GHSA-4rvg-555h-r626 fixed 0.12.17, fix 6db3cf8e5b4cfb2a3cd1d99a813b50b2d5d363bb is ancestor of pinned 1.17.3. Provider CVE https://www.cve.org/CVERecord?id=CVE-2018-9057 affects through v1.12.0; pinned v6.22.0 source internal/service/iam/user_login_profile.go uses crypto/rand.Int(rand.Reader, charsetSize), not vulnerable PRNG. Both observations support version-attribution false positive assessment, not scan acceptance. Exact release refs verified by GitHub API. Go 1.27.5 source cmd/go/internal/load/pkg.go stamps VCS-derived version and dirty state; provider's unversioned module path with go.mod means v6 tag may not satisfy semantic import version rules (modfetch/coderepo.go). Do not falsify module path/version or hide dirty state.
- Candidate fix: fetch exact upstream release tag and verify pinned commit, preserve true VCS metadata; generate provider Dockerfile without original init layer, initialize directly from mirror, verify one physical provider binary and exact SHA-256 of executable before and after provisioning, retain generated Dockerfile and runtime hash evidence. Keep Trivy raw HIGH/CRITICAL gate and full JSON. No VEX filter or ignore; historical findings may remain until scanner attribution is corrected or an explicitly reviewed policy decision is made. Default image unchanged. CI pending.

## Candidate identity verification — run 52250616801
- Source 5c9789b; both independent builds, tag verification, OPA 36/36, 17 resources, E2E 12/12, TLS and encrypted index runtime PASS; STEP 03 52250616692 PASS. Core SHA-256 c9ac1992f0753f69b95b1f0e8c80ee952fe788073a31e9e276f1d46a74ff8729 matches built image executable; Provider SHA-256 f82791baeaf3bf75841f33eb6fcd08494a3e0363e1d11258552aef2b5bf379f5 matches initialized executable; old provider absent. Core artifact 18032770395, provider 18032451852; job log JSON confirms Core v1.17.3+dirty now has zero HIGH/CRITICAL, provider rebuild has zero original dependency findings but CVE-2018-9057 remains on pseudo-version. Independent image scans still red due to unchanged counterpart (Core candidate 57 findings; provider candidate 5+1).
- Attribution cause: pinned Trivy v0.69.3 pkg/dependency/parser/golang/binary/parse.go chooses ldflags version for pseudo-version, but isVersionXKey only accepts .version or .ver, not upstream .ProviderVersion. Go 1.27.5 cmd/go/internal/load/pkg.go omits -ldflags in build info when -trimpath is enabled. Candidate introduces conventional version.Version symbol initialized to dev with ProviderVersion alias; linker sets the same real base release 6.22.0 as previous build. No module path or pseudo-version rewriting, preserve dirty VCS and source patch; provider-only omission of trimpath retains linker flags and may expose non-secret CI build paths/reduce cross-path reproducibility. Unit test validates actual provider version, build-info asserts flag and dirty status, scanner inventory must explicitly identify main module as 6.22.0, no missing-package acceptance. Raw Trivy HIGH/CRITICAL exit remains unchanged. Core path unchanged. Candidate CI pending; no combined image or promotion yet. References: https://github.com/aquasecurity/trivy/blob/v0.69.3/pkg/dependency/parser/golang/binary/parse.go and https://github.com/golang/go/blob/go1.27.5/src/cmd/go/internal/load/pkg.go

## Combined patched Terraform image candidate — 28/12/2026
- Independent CI 52256196808 on f94e716 completed: Core job 161598758150 and Provider job 161598757868 both built, SHA-256 verified, OPA 36/36, apply 17 resources, E2E 12/12 (37.66s/37.48s), encrypted index runtime PASS. Core SHA c9ac1992f0753f69b95b1f0e8c80ee952fe788073a31e9e276f1d46a74ff8729; Provider SHA 9b783eb750bc43817050e01b9ab5de4a5eea65c06e7eb1053636c10165311970. Core artifact 18034337692, Provider 18033099791. Trivy job JSON: zero HIGH/CRITICAL on each rebuilt binary, Provider main module attribution verified 6.22.0. Historical CVE-2019-19316 and CVE-2018-9057 absent; independent image gates remain red only for stock counterpart (57 and 5 findings respectively). STEP 03 52256196866 PASS. All 62 original findings absent on respective rebuilt binaries, not yet verified together.
- Combined candidate now selected in full DevSecOps MVP local job via COMPOSE_FILE override. Rebuild from pinned upstream tags/commits with existing verified script, Go 1.27.5, module checksum verification, source patches and build metadata retained. Dockerfile.combined copies both binaries before init, uses local provider mirror and network-disabled init, verifies hashes and one physical provider; non-root and TLS/OPA/least privilege unchanged. Full six-image Trivy/SBOM and FS gates retained; added package inventory checks for both binary main modules, Go version and x/net, no suppression. All quality/secrets, health, E2E, persistence and aggregate gates retained. Longer local job timeout 100 min for two builds. Default local Dockerfile and STEP 03 baseline remain unchanged until combined candidate verified per ADR-002; no promotion or claim of full image clean yet. Known FS blockers AWS-0089 and two AWS-0123 remain. Source module lock snapshots and provenance uploaded; independent build paths may vary Provider hash. No architecture change, AWS real or main merge. CI pending.

## Combined Terraform acceptance and S3 access logging probe — run 52261345460
- Source 6930861; STEP 03 52261345478 PASS. MVP local job 161615712241: rebuild and identity checks PASS, Core SHA c9ac1992f0753f69b95b1f0e8c80ee952fe788073a31e9e276f1d46a74ff8729, Provider SHA 268624e475b138ce81b8af057d6dff68d6410814287cc2e33260f09fffc4ea1f; OPA 36/36, 17 resources, E2E 12/12 (37.49s), TLS, isolation, health, persistence, encrypted-index runtime all PASS. All six image scan/SBOM checks PASS, both rebuilt main modules identified with zero HIGH/CRITICAL. 62 initial image findings absent in combined candidate, no suppression. Artifact 18038690419. Quality and secrets PASS. FS gate and aggregate FAIL only for existing AWS-0089 LOW and two AWS-0123 MEDIUM. Combined CI toolchain verified; local default baseline remains separate until an explicit reproducible promotion, no architecture change.
- Next isolated candidate: S3 access logging probe on two random disposable buckets in CI only, no mutation of sentinel-evidence. Source SSE-KMS, target SSE-S3, four public access block flags on both; destination policy only logging.s3.amazonaws.com s3:PutObject exact prefix, aws:SourceArn and aws:SourceAccount; read back policy/logging/encryption, ensure target has no logging, perform source roundtrip, observe actual matching log record and AES256 metadata within 30-second polling window. No synthetic logs written to target; no payload or log content emitted. API errors recorded as diagnostic outcomes, not acceptance; metadata mismatches fail. No log observed in bounded window is inconclusive (AWS best-effort delivery). Terraform/OPA unchanged until probe results; no finding claimed fixed. Existing security gates unchanged, CI pending. AWS reference: https://docs.aws.amazon.com/AmazonS3/latest/userguide/enable-server-access-logging.html and https://docs.aws.amazon.com/AmazonS3/latest/userguide/ServerLogs.html

## S3 access logging Terraform candidate — 28/12/2026
- Verified CI 52266322101 (cd054e3), local job 161632145584: OPA 36/36, E2E 12/12 (37.63s), six image scan PASS, both rebuilt binaries 0 HIGH/CRITICAL; regression 52266322218 PASS. Artifact 18039342389. Disposable logging probe verified configuration, policy, SSE-KMS source, SSE-S3 target, no recursion and roundtrip. Delivery not_observed_within_30s; inconclusive. FS still AWS-0089 + AWS-0123 twice.
- Candidate adds six Terraform resources (23 total): dedicated sentinel-access-logs bucket, four public block flags, SSE-S3, versioning, exact log delivery bucket policy and evidence logging. No runtime IAM changes. OPA validates exact plan/state configuration and rejects wrong target, recursion, public access, grants, prefix, encryption, versioning and broad policy. State extraction limited to selected fields. Runtime readback is a separate mandatory check; disposable actual delivery diagnostic remains separate and does not claim delivery. Existing gates unchanged. Scanner may flag the deliberately non-logging destination for AWS-0089 or SSE-S3 for AWS-0132; do not enable recursive logging or suppress finding. CI pending, no claim of clearance until verified.

## S3 logging OPA syntax correction — 28/12/2026
- CI 52278151992 on c3ea8e14: local job 161671463683 failed loading policy at terraform.rego:345: rego_parse_error: unexpected default keyword. Combined source rebuild, quality, secrets and STEP 03 52278151834 PASS; MVP apply/E2E/image scan skipped. FS scan reports only two AWS-0123 MEDIUM, AWS-0089 absent; not yet logging acceptance. Artifact 18043107772.
- Fix reserved Rego identifier default -> encryption_default in valid_logging; predicates, exact logging policy, tests and gates unchanged. Re-run full CI after fix. Runtime configuration and actual delivery remain separate; no claim of delivery or new combined-image scan until evidence. Automation was observed disabled before this manual turn; left unchanged.

## S3 logging negative-test fixture and fail-closed correction — 28/12/2026
- CI 52294417670 (db84e48), local job 161725620247: Rego parse fixed, OPA 50/51; test_logging_missing_denied failed. Trace shows valid_logging(bad) correctly rejects missing resource, but object.union recursively merges nested objects and restores the removed key when constructing the post-apply test input. FS scan still only two AWS-0123 MEDIUM, no AWS-0089; apply/E2E/image scan skipped. Quality/secrets PASS.
- Replace all eight logging state test inputs with explicit JSON Patch replacement of /logging, preserving negative assertions. Guard state lookup with object.get(input, "logging", {}) and require object type, so entirely missing/null logging is denied rather than undefined; add tests for missing field, null and missing plan resource (54 tests expected). Move existing OPA gate before expensive combined Go source rebuild to fail fast; no removal of any gate or runtime permission change. CI pending; no claim of 23 applied resources or new E2E/log delivery. Automation still disabled; unchanged.

## S3 logging known-plan bucket references — 28/12/2026
- CI 52298952563 on 1f6a564, local job 161740714084: OPA 54/54, quality/secrets and combined source rebuild PASS. Isolated KMS apply 2 resources PASS; full plan 21 creates, OPA gate exit 1 before apply. Plan log shows bucket and target_bucket unknown for logging, policy, public block, encryption and versioning because .id is computed; strict logging predicate expects known names. E2E, image scan and runtime logging skipped. FS reports only AWS-0123 twice, AWS-0089 absent. Artifact 18053226498.
- Replace six logging bucket references from computed .id to explicit .bucket attributes; preserve dependency graph, exact names, all existing OPA conditions and state checks. Add safe reason-code output on policy failure (only static deny messages, no raw plan/state) with existing fail-defined gate retained. CI pending; 23 planned, only 2 applied in prior run, no runtime acceptance. Automation remains disabled, unchanged.

## S3 access logging configuration acceptance — CI 52310811160
- Verified 951f323, local job 161780652796: OPA 54/54; pre/post apply PASS; 2 + 21 = 23 resources created; E2E 12/12 (37.56s), TLS, isolation, health, persistence, encrypted index runtime 8/8, quality/secrets and all six image scans/SBOM PASS. STEP 03 52310811098 PASS. Artifact 18057483240. FS and aggregate FAIL only for two AWS-0123 MEDIUM; AWS-0089 absent. No regression requiring correction in logging configuration.
- Runtime terraform_s3_logging_configuration verified all six checks (BlockPublicAccess, GetBucketLogging, GetBucketPolicy, NoRecursiveLogging, TargetSSES3, TargetVersioning). Separate disposable delivery experiment still not_observed_within_30s; configuration verified, delivery inconclusive, no fabricated logs, no claim of unsupported service. No AWS real or suppression. Keep STEP 04 open for P1 STS/roles/session refresh, delivery and recovery/replay; no new implementation in this acceptance-only turn. Automation observed disabled again, unchanged.

## P1 disposable STS role compatibility candidate — 29/12/2026
- Baseline executable 951f323, CI 52310811160 verified OPA 54/54, 23 resources, E2E 12/12, logging configuration 6/6, six image scans 0 HIGH/CRITICAL. HEAD 96568ce documentation only; AWS-0123 x2 remain. Automation observed disabled; unchanged.
- Add isolated CI-only probe_sts_roles.py: two random issuer users and two roles, exact trust and assume-only policy readback; explicit local HTTPS/CA/account; temporary credentials, exact assumed-role identity, absent/wrong token and cross-role negative checks, fresh AssumeRole from scoped issuer, botocore automatic refresh using short local cache expiry and forced refresh failure. No provisioner passed to scoped clients, no secrets emitted, disposable emulator cleanup. SDK refresh test does not prove server-side expiration; 900s requested duration, actual expiration checked only if returned remaining lifetime <=30s, otherwise explicitly untested. API errors/negative unexpected successes are diagnostic blockers, not acceptance. No application credential provider, runtime IAM, Terraform inventory or OPA changes yet; no AWS-0123 suppression. CI pending. Next evaluate actual results before role migration; secure long-lived issuer lifecycle after bootstrap remains open. No claim of production IAM enforcement.

## P1 STS compatibility verification and real expiration candidate — 29/12/2026
- CI 52344024682 on 665d2da, local job 161894374985: STS diagnostic 16/17 outcomes as expected; both roles assume, exact identity, missing/wrong tokens InvalidClientTokenId, cross-role AccessDenied, both reissue, API SDK refresh/failure PASS; real expiry untested (898 seconds remaining). OPA 54/54, 23 resources, E2E 12/12 (37.59s), six image scans 0 HIGH/CRITICAL, logging configuration/KMS/health/persistence PASS, STEP 03 52344024740 PASS. Artifact 18073021411. FS and aggregate FAIL only two AWS-0123. Automation observed disabled, unchanged.
- Extend same disposable probe: exact per-role permissions on a random encrypted SQS queue, verify policy readback, API send/worker receive-delete and wrong-action negative tests. Both roles SDK refresh/fail-closed; wait for unmodified actual expiration of both original 900s tokens (bounded 960s), test rejection and fresh reissue afterward. No host time manipulation or fake token expiry, no credentials emitted. Existing CI timeout 100m unchanged; adds up to 16m to local job. Probe remains diagnostic; role migration and production IAM enforcement not claimed; secure issuer lifecycle after bootstrap and full S3/DDB/KMS role compatibility remain open. No application/infra/OPA or gate changes; no AWS-0123 suppression. CI pending.

## P1 STS expiry acceptance and Worker storage role candidate — 29/12/2026
- CI 52422237466 on ff22f11, local job 162160772267: all 27 STS outcomes expected; both original sessions rejected after real expiry (SignatureDoesNotMatch, not ExpiredToken), both post-expiry reissue and SDK refresh/failure PASS; SQS role roundtrip PASS and wrong action AccessDenied. OPA 54/54, 23 resources, E2E 12/12 (37.49s), six image scans 0 HIGH/CRITICAL, logging configuration and KMS runtime PASS; STEP 03 52422237497 PASS. Artifact 18104912684. FS and aggregate FAIL only AWS-0123 twice. Automation disabled, unchanged.
- Add disposable Worker role KMS probe with two random buckets, two random encrypted tables, three distinct CMKs and exact account-delegation key policies, issuer trust and assume-only policy, scoped Worker role policy matching ADR-002 S3 prefix and DynamoDB table/account conditions. Explicit TLS endpoint/CA, temporary credentials only for Worker calls. Positive S3 put/head/get with exact SSE-KMS metadata and payload; DDB conditional reserve/read/complete/read. Negative out-of-prefix, wrong bucket/table, deletion, direct KMS calls despite matching contexts (missing ViaService), unrelated key and KMS admin. Only authorization-specific error codes accepted as negative evidence; unexpected success/errors/not_run are diagnostic blockers, not acceptance. Provisioner seeds separate controls and valid ciphertexts, no production resource changes or raw credentials/payloads emitted. Existing CI gates, Terraform inventory, runtime roles and app unchanged; AWS-0123 still open. CI pending; secure issuer lifecycle after bootstrap remains open.

## P1 KMS administrative authorization diagnostic — 31/12/2026
- Verified CI 52438144770 on 21b1bd9: OPA 54/54, Terraform 2+21 resources, E2E 12/12 (37.50s), all six image scans/SBOM and persistence PASS; STEP 03 52438144707 PASS. Artifact 18112212157. FS/aggregate FAIL only AWS-0123 twice. STS all 27 outcomes expected; Worker role probe 24/25 expected, DenyKMSAdmin unexpected_success. Original operation is DisableKey on the disposable unrelated CMK; role allows only scoped data-plane KMS operations, not DisableKey. Prior probe did not verify state mutation; root cause not yet proven.
- Candidate: preserve original negative test, add provisioner positive disable/enable control with DescribeKey readback, record before/after state for the Worker implicit deny and a separately assumed explicit session-policy deny, restore the disposable key after each case. No real keys, permission expansion, runtime migration, scanner suppression or changes to existing diagnostic/gate semantics. Unexpected API success and unexpected mutation remain distinct blockers; explicit deny outcome is not a workaround or proof of general IAM enforcement. CI pending. Secure issuer lifecycle and both AWS-0123 remain open.

## 31/12/2026 — P1 DisableKey mutated the disposable CMK
- dev 7fa255862b4762da9775037b40e8099c7b5fdf6e, DevSecOps 52926301462 FAIL, local job 163858125751, artifact 18316740086. STEP 03 52926301556 PASS. OPA 54/54, E2E 12/12 (37.64s), quality and secrets passed. FS failed AWS-0123 at local/main.tf:192,208. Existing probe was diagnostic and returned zero despite two successful DisableKey calls and two observed mutations.
- Provisioner control passed. Worker and explicit session Deny both changed the unrelated key from Enabled to Disabled. Direct KMS data negatives rejected. Strong evidence of a local authorization gap. Session policy support alone cannot explain the original implicit case. No production inference.
- Candidate adds a role-level Deny with policy readback, fresh identity and same-object S3 control. Require all 36 outcomes after scans, including unchanged key state. Local compile, YAML parse, validator cases and rejection of prior report passed. New CI pending. Keep runtime unchanged. Post-bootstrap issuance, revocation, recovery/replay, log delivery, dependency lock audit and acceptance open. Automation re-enabled hourly, previous pause cause unavailable.
