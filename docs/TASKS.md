# Implementation Roadmap
ADR-001 approved. Tuần tự trên dev, mỗi bước commit riêng; chỉ chuyển bước khi người dùng duyệt và Done đạt. Cập nhật STATE.md với kết quả thật. Không merge main trước MVP hoàn tất/security review/phê duyệt.

## Bước 1 — Ingestion API & Event Contract (DONE)
Scope: services/ingestion-api/, contracts/, docs/STATE.md.
- [x] FastAPI POST /v1/events, Pydantic, OpenAPI, event-v1 JSON Schema và versioning.
- [x] JWT chữ ký/issuer/audience/expiry, bind source với identity, validation, local limit 60/phút/client.
- [x] boto3 SQS producer, explicit endpoint local fail closed, không hardcode credential, 202 chỉ sau ACK.
- [x] Dockerfile multi-stage non-root; unit test mock SQS không gọi mạng.
**Done:** 202 và đúng message; schema/auth/forbidden 4xx; quá limit 429; SQS lỗi không 202; thiếu endpoint local bị từ chối; contract/lint/unit test pass; cập nhật STATE. Không worker/infra/CI.

**Acceptance evidence:** [Actions run 51888678227](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51888678227), 8/8 gates passed, 43 tests, 98% coverage, 0 HIGH/CRITICAL in scanned image. Verified commit `d337c59119b0ea2b0b4392d1ee43826ae97bfae0`.

## Bước 2 — Evidence Worker (DONE)
Scope: services/evidence-worker/, STATE.md.
- [x] SQS polling, retry/backoff, visibility timeout, delete chỉ sau thành công; DLQ infra bước 3.
- [x] DynamoDB conditional write source + event_id; PENDING → COMPLETED, recovery và race.
- [x] SHA-256 canonical event, deterministic S3 key, conflict cùng ID khác hash, không overwrite evidence khác nội dung.
- [x] Dockerfile non-root; unit test mock SQS/S3/DynamoDB.
**Done:** duplicate không tạo logical evidence mới; conflict không overwrite; retry partial failure an toàn; ACK sau archive/index; lint/unit pass; DLQ thật deferred bước 3.

**Acceptance evidence:** [Actions run 51891354052](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51891354052), 8/8 gates passed, 25 tests, 77% coverage, 0 HIGH/CRITICAL in scanned image. Verified commit `180242d723ceae4a0a5812b55c026491c0ca9828`. Real emulator integration deferred to Step 3.

## Bước 3 — Infrastructure & Local Runtime (READY — chờ giao nhiệm vụ)
Scope: infra/terraform/, scripts/, docker-compose.yml, tests/integration/, hướng dẫn local và STATE.
- [ ] Pin aws-emulator; kiểm tra API, Terraform provider, persistence, DLQ; ghi giới hạn.
- [ ] Provision SQS/DLQ, S3, DynamoDB; IAM least privilege runtime/provisioner; state local/production tách.
- [ ] Compose network isolation, chỉ expose API, explicit endpoint/credential giả, chặn egress AWS thật.
- [ ] Integration test, bootstrap/cleanup; không deploy AWS thật.
**Done:** hai service local E2E, xác nhận S3/index, duplicate/retry/DLQ, Terraform validate/integration pass, không AWS account/call; báo blocker nếu emulator thiếu tính năng, không giả lập kết quả hay tuyên bố IAM enforced.

## Bước 4 — DevSecOps Pipeline (BLOCKED BY 3)
Scope: .github/workflows/, policies/opa/, tests/security/, tests/e2e/, docs/threat-model.md, STATE.
- [ ] Actions Ruff/Pytest/Bandit/Gitleaks/Trivy/SBOM/Terraform/OPA.
- [ ] OPA least privilege, public access; positive/negative tests.
- [ ] E2E emulator CI, không AWS credential thật; pin dependencies/actions; scan report.
**Done:** pipeline xanh baseline; policy violation bị chặn trong test; E2E pass; SBOM/report truy xuất được; required checks/branch protection nếu có quyền, nếu không ghi blocker. PR dev → main chỉ sau review và người dùng duyệt.

## Handoff
> Đọc AGENTS.md, docs/ARCHITECTURE.md, docs/STATE.md và docs/TASKS.md. Bắt đầu triển khai Bước 3 trong docs/TASKS.md khi được người dùng giao, xong thì cập nhật lại docs/STATE.md.
