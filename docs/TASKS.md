# Implementation Roadmap
ADR-001 và [ADR-002](adr/ADR-002.md) đã duyệt. Tuần tự trên dev, mỗi bước commit riêng; chỉ chuyển bước khi người dùng duyệt và Done đạt. Cập nhật STATE.md với kết quả thật. Không merge main trước MVP hoàn tất/security review/phê duyệt.

## Bước 1 — Ingestion API & Event Contract (DONE)
Scope: services/ingestion-api/, contracts/, docs/STATE.md.
- [x] FastAPI POST /v1/events, Pydantic, OpenAPI, event-v1 JSON Schema và versioning.
- [x] JWT chữ ký/issuer/audience/expiry, bind source với identity, validation, local limit 60/phút/client.
- [x] boto3 SQS producer, explicit endpoint local fail closed, không hardcode credential, 202 chỉ sau SQS ACK.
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
- [ ] Khóa dependency Python — năm tệp lock, cài từ wheel cục bộ và scan đã PASS CI 52993076106. 58/58 wheel hashes verified against PyPI, require-hashes tamper rejection, offline Docker builds, six image scans/SBOM and E2E PASS in 53084349389 on 4def244; STEP 01/02 53084349439/53084349443 PASS. Python hash locking accepted; OS package locking remains open.
- [ ] E2E emulator CI, không AWS credential thật; pin dependencies/actions; scan report.
**Done:** pipeline xanh baseline; policy violation bị chặn trong test; E2E pass; SBOM/report truy xuất được; required checks/branch protection nếu có quyền, nếu không ghi blocker. PR dev → main chỉ sau review và người dùng duyệt.

### Phần đã duyệt trong Bước 4

- [x] P0 — Kiểm chứng bản vá Terraform CLI/provider và quét lại đủ sáu image. Combined image verified in 52261345460 (36 OPA, 17 resources, 12 E2E, 0 HIGH/CRITICAL across six images); S3 Control compatibility limitation remains documented separately. Local default still baseline.
- [x] P0 — Lập bảng tương thích STS, KMS, S3 Logging cho AWS Emulator 1.0.1400. Xem [Learning Journal](learning/STEP-04-devsecops.md#compatibility-1400). Các ca không đạt vẫn chặn nghiệm thu tương ứng.
- [ ] P1 — CI 52984310243 xác minh 28/28 STS và 5/5 kiểm tra refresh, thu hồi issuer sau bootstrap trên danh tính tạm. Worker 30/36. Cả ba phiên vẫn tắt được khóa. Giữ chặn chuyển runtime sang IAM Roles và giữ nguyên hai AWS-0123 cho đến khi có biện pháp đạt tiêu chí.
- [ ] P2 — Thử KMS cho S3 (disposable SSE-KMS verified in 52142995709; Terraform/IAM/OPA verified in 52200787713; AWS-0132 cleared), sau đó đánh giá DynamoDB (disposable KMS probe verified in 52217881190; Terraform/OPA candidate regressed E2E in 52220113356; rollback and worker baseline diagnostic PASS in 52221741773; A/B verified AccessDeniedException in 52223528101; scoped index KMS fix verified in 52233987425, AWS-0025 cleared). Kiểm tra log, phục hồi và replay riêng. CI 52977527718 xác minh ngắt khóa evidence, PENDING → DLQ → replay và đối soát S3/index. Log delivery và các ca lỗi khác vẫn mở. CI 53005758607 xác minh gián đoạn Worker trước khi nhận message: API 202 khi Worker dừng, restart không gửi lại, đối soát S3/index đạt.
- [x] Phase B — Independent A/B experiment completed (53058737819 / 53058737951): signed RPM identity verified, regression checks passed, both Worker authorization 30/36, S3 Control EndpointConnectionError; both gates FAIL. Experiment complete, promotion NOT accepted.
- [x] OS M0 — native/scanner inventory 6/6 both A/B; actual ZIP artifacts 18410774212/18411287089 downloaded and compared, 29/29 x4, 39/39 Terraform, 157/157 emulator. STEP03 53159218635 PASS. No new regression.
- [x] OS M1.1 — manifest and byte-verifier synthetic tests 6/6 PASS in baseline/candidate CI 53248791776/53248791804 on 7f05b40 and acquisition CI53267699176. This is not approved package input.
- [x] OS M1.2–M1.3 — Local CAS and negative USTAR tests 13/13 PASS in both runs 53248791776/53248791804 and acquisition CI53267699176. Accepted within documented owner-controlled Linux/synthetic-fixture scope, not vendor trust or durable shared storage.
- [x] OS M1.4a — real AL2023 RPM acquisition verified in [53267699176](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699176) on 3d4d592. Exactly52 RPMs, 29,638,296 package bytes; native signatures/header identities/repository checksums, NOKEY and payload-tamper rejection, installed inventory unchanged. Artifact18452867961 actually read. Existing4/6/13 and new17 guard tests PASS. No installation/publication/approved lock. See [acceptance](STEP04-M1.4-acceptance.md) and [CI fixes](STEP04-M1.4-ci-fixes.md).
- [x] Gitleaks — owner-approved exact historical fingerprint on 3ed31af. [53282857167](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53282857167) secrets PASS, historical assignment verified and two synthetic findings blocked. Full history and default rules preserved. [Disposition](STEP04-public-key-digest-finding.md).
- [x] OS M1.4a follow-up — d7792fa, [53283235411](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283235411). Real 56-member USTAR imported and 52 RPMs reverified offline in disposable CAS, independent reference matched. [Evidence](STEP04-M1.4-vendor-evidence.md).
- [x] OS M1.4b acquisition — bf757da, [53283719825](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283719825). Native verification of 4 signed Alpine indexes, 8 Python and 10 Terraform APKs. Both reports independently compared.
- [x] OS M1.5 — d022c71, [53291106573](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106573). Two independent candidate manifests, separate Alpine CAS, private backup copies and offline restore from scratch. 8 + 10 APKs, four signed indexes and five negative recovery controls per family. [Input review and recovery](STEP04-M1.5-alpine-lock-review.md).
- [ ] OS M1 remaining — independent input approval per descriptor, durable retention and off-host restore. Review redistribution and storage before publication. [Plan](STEP04-os-package-locking-plan.md) and [storage proposal](STEP04-os-package-storage-proposal.md) apply. No automatic M2 acceptance or runtime change.
- [x] Earlier regression inspected. STEP03 53267699123 PASS. MVP 53267699111 and 53268040910 FAIL. See [STATE](STATE.md) for the PyPI timeout, artifact results and follow-up regression.
- [ ] STEP04 regression on d022c71 — STEP03 53291106569 PASS, MVP 53291106549 and emulator candidate 53291106612 FAIL. Both quality jobs and secrets passed. Two AWS-0123 findings and Worker KMS 30/36 still block acceptance. [Full run comparison](STATE.md#final-regression-for-d022c71).
- [ ] Resolve emulator compatibility blockers before promotion, provider upgrade or runtime IAM role migration. Keep pinned baseline and all gates.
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

Đọc [AGENTS.md](../AGENTS.md), [ADR-001](ARCHITECTURE.md), [ADR-002](adr/ADR-002.md), [STATE](STATE.md), [M1.4 handoff](STEP04-M1.4-al2023-acquisition.md), [acceptance](STEP04-M1.4-acceptance.md) và [public-checksum finding](STEP04-public-key-digest-finding.md). Kiểm tra HEAD và CI, tiếp tục mục chưa đạt. Chỉ áp dụng đúng ngoại lệ checksum đã duyệt, không force push; không đóng STEP04 khi gate còn đỏ. Lịch sử STATE trước 7f05b40 được bảo toàn trong [STATE history](STATE-history-through-7f05b40.md).
