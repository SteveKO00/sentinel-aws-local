# Implementation Roadmap
ADR-001 và [ADR-002](adr/ADR-002.md) đã duyệt. Tuần tự trên dev, mỗi bước commit riêng; chỉ chuyển bước khi người dùng duyệt và Done đạt. Cập nhật STATE.md với kết quả thật. Không merge main trước MVP hoàn tất/security review/phê duyệt.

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

## Bước 3 — Infrastructure & Local Runtime (DONE)
Scope: infra/terraform/, scripts/, docker-compose.yml, tests/integration/, hướng dẫn local và STATE.
- [x] Pin aws-emulator; kiểm tra API, Terraform provider, persistence, DLQ; ghi giới hạn.
- [x] Provision SQS/DLQ, S3, DynamoDB; IAM least privilege runtime/provisioner; state local/production tách.
- [x] Compose network isolation, chỉ expose API, explicit endpoint/credential giả, chặn egress AWS thật.
- [x] Integration test, bootstrap/cleanup; không deploy AWS thật.
**Done:** hai service local E2E, xác nhận S3/index, duplicate/retry/DLQ, Terraform validate/integration pass, không AWS account/call; báo blocker nếu emulator thiếu tính năng, không giả lập kết quả hay tuyên bố IAM enforced.

**Acceptance evidence:** [Actions run 52051152556](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52051152556), verified commit `2e0777d1d50b1434c5ebd5091d2768a7da15eea9`; 9 resources, 7 tests, host TLS/rejection, disposable persistence and cleanup passed. IAM enforcement not proven; see STATE.md and LOCAL_RUNTIME.md.

## Bước 4 — DevSecOps Pipeline (IN PROGRESS — candidate)
Scope: .github/workflows/, policies/opa/, tests/security/, tests/e2e/, docs/threat-model.md, STATE.
- [ ] Actions Ruff/Pytest/Bandit/Gitleaks/Trivy/SBOM/Terraform/OPA.
- [ ] OPA least privilege, public access; positive/negative tests.
- [ ] E2E emulator CI, không AWS credential thật; pin dependencies/actions; scan report.
**Done:** pipeline xanh baseline; policy violation bị chặn trong test; E2E pass; SBOM/report truy xuất được; required checks/branch protection nếu có quyền, nếu không ghi blocker. PR dev → main chỉ sau review và người dùng duyệt.

### Phần đã duyệt trong Bước 4

- [x] P0 — Kiểm chứng bản vá Terraform CLI/provider và quét lại đủ sáu image. Combined image verified in 52261345460 (36 OPA, 17 resources, 12 E2E, 0 HIGH/CRITICAL across six images); S3 Control compatibility limitation remains documented separately. Local default still baseline.
- [ ] P0 — Lập bảng tương thích STS, KMS, S3 Logging theo phiên bản emulator. Read-only discovery verified in 52122885079; S3 Control connection fails. Disposable KMS round-trip verified in 52140710342; STS session remains open; disposable S3 logging configuration verified in 52266322101; delivery unobserved within 30s; Terraform/OPA configuration verified in 52310811160 (951f323): OPA 54/54, 23 resources, E2E 12/12, runtime configuration 6/6, AWS-0089 absent; actual delivery not observed within 30s, STS still open.
- [ ] P1 — Thử provider riêng, role, hết hạn, cấp lại phiên, OPA trước và sau apply. CI 52344024682 verified AssumeRole, identity, token/cross-role rejection, reissue and API SDK refresh/failure; real expiry untested. CI 52422237466 verified all 27 STS outcomes including both real expirations, refresh and SQS role authorization. Worker S3/DDB/KMS role probe 52438144770: 24/25 expected; DisableKey unexpectedly succeeded. CI 52926301462 confirmed actual Enabled → Disabled mutations for implicit and explicit session Deny. CI 52935285484 confirmed implicit, explicit session and explicit role Deny all allow DisableKey and mutate the disposable CMK; 30/36 outcomes expected; late authorization gate FAIL. P1 runtime promotion blocked; no gate waiver or emulator change. Isolated issuer refresh and revocation candidate pending CI. Runtime lifecycle still open.
- [ ] P2 — Thử KMS cho S3 (disposable SSE-KMS verified in 52142995709; Terraform/IAM/OPA verified in 52200787713; AWS-0132 cleared), sau đó đánh giá DynamoDB (disposable KMS probe verified in 52217881190; Terraform/OPA candidate regressed E2E in 52220113356; rollback and worker baseline diagnostic PASS in 52221741773; A/B verified AccessDeniedException in 52223528101; scoped index KMS fix verified in 52233987425, AWS-0025 cleared). Kiểm tra log, phục hồi và replay riêng. CI 52977527718 xác minh ngắt khóa evidence, PENDING → DLQ → replay và đối soát S3/index. Log delivery và các ca lỗi khác vẫn mở.
- [ ] Đối chiếu tất cả phát hiện với CI. Giữ Bước 4 mở nếu gate chưa đạt, kể cả khi emulator thiếu API.

## Lộ trình mở rộng sau MVP

Các bước dưới đây mở rộng năng lực đã thử trong Bước 4. Không chuyển lỗi chặn nghiệm thu sang các bước này.

| Bước | Phạm vi | Kết quả mong đợi |
|---|---|---|
| 05 | Identity & Access Management | Kiểm thử vòng đời danh tính dài hạn, tách quyền và thay phiên |
| 06 | Data Protection & Audit | Chính sách khóa, lưu giữ và bằng chứng truy vết |
| 07 | Observability & Incident Recovery | Chỉ số vận hành, quy trình replay, đối soát và diễn tập sự cố |
| 08 | Production Architecture Blueprint | Thiết kế EKS, Pod Identity, CloudTrail, CloudWatch và Object Lock. Chưa cấp quyền triển khai |

## Handoff

Đọc [AGENTS.md](../AGENTS.md), [ADR-001](ARCHITECTURE.md), [ADR-002](adr/ADR-002.md) và [STATE](STATE.md). Kiểm tra HEAD và CI, tiếp tục mục chưa đạt của Bước 4. Ghi bằng chứng thực tế trước khi đánh dấu DONE.
