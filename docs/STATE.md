# Project State
Ngày cập nhật: 2026-12-26
ADR-001: APPROVED.
Repository: SteveKO00/sentinel-aws-local; branch dev; main chỉ merge PR sau MVP và phê duyệt.

## Trạng thái
- [x] Chốt execution-flight-recorder, hai microservices.
- [x] Soạn bốn file agent memory.
- [x] Kiểm tra GitHub API: pull/push/admin được báo true; dev tồn tại; baseline chỉ README.md và .gitignore.
- [ ] Bước 1 — chưa viết code/test.
- [ ] Bước 2 — chưa triển khai.
- [ ] Bước 3 — chưa triển khai.
- [ ] Bước 4 — chưa triển khai.

Git CLI trong môi trường agent không phân giải được github.com; dùng GitHub API đọc/ghi dev. Commit bootstrap chứa tài liệu này; xác minh SHA/ref sau khi push. Không sửa main.

## Quyết định
- Monorepo hai service độc lập: ingestion-api, evidence-worker.
- HTTP JWT → SQS → worker → S3 + DynamoDB; DLQ; at-least-once, eventual consistency.
- POST /v1/events, 202 sau SQS ACK, versioned schema; local 60 request/phút/client.
- Idempotency source + event_id; SHA-256, deterministic key, PENDING/COMPLETED, conflict nếu ID trùng khác hash.
- SigV4, IAM least privilege, OPA, non-root; local-first không AWS thật.
- aws/aws-emulator, Terraform, Docker Compose, GitHub Actions; production EKS/AWS managed.

## Risks / blockers
| ID | Rủi ro | Hành động |
|---|---|---|
| R01 | Git CLI DNS lỗi; API quyền ghi cần xác minh bằng ref update | Dùng API; không force push |
| R02 | Chưa pin/kiểm chứng emulator SQS/S3/DynamoDB/Terraform/DLQ/persistence | Bước 3 smoke test, ghi API thiếu |
| R03 | Emulator không chứng minh IAM/Object Lock | OPA bước 4; AWS thật riêng khi duyệt |
| R04 | Gọi nhầm AWS/ambient credentials | Endpoint fail closed, credential giả, egress isolation, negative test |
| R05 | S3/DynamoDB không atomic, duplicate/crash/race | Bước 2 recovery, conditional updates, conflict |
| R06 | Hash không tamper-proof | Không tuyên bố bất biến; Object Lock production |
| R07 | JWT issuer/key/source binding/schema limits/canonicalization chưa chốt chi tiết | Bước 1/2 ghi assumptions và test |
| R08 | In-memory limiter không đồng nhất replica | Local một instance, production gateway/WAF |

## Next action
Bước 1 trong TASKS.md: chỉ ingestion-api, contracts và STATE.md. Không worker, infra, CI trước scope. Mỗi bước commit dev riêng; review trước bước tiếp.
## Verification
Chưa chạy lint/test/scan/compatibility; các lệnh AGENTS.md là mục tiêu, không phải kết quả.
