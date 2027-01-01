# AGENTS.md — execution-flight-recorder

## Quy tắc làm việc
- ADR-001 vẫn có hiệu lực. ADR-002 đã được duyệt có điều kiện ngày 27/12/2026. Đọc docs/ARCHITECTURE.md, docs/adr/ADR-002.md, docs/STATE.md và docs/TASKS.md trước khi sửa repo. Không xin duyệt lại các thử nghiệm local đã chốt.
- Xác minh HEAD dev và CI trước khi làm. Nếu HEAD chỉ đổi tài liệu, đối chiếu run của commit đổi mã gần nhất. Phối hợp lượt tự động và thủ công để không commit trùng. Ghi SHA, run, kết quả và blocker vào STATE.md. Khi thay đổi kiến trúc đã chạy, cập nhật sơ đồ README.md và phân biệt với mục tiêu.
- Repository SteveKO00/sentinel-aws-local; chỉ phát triển và commit trên dev. Không push main, không force push. Merge dev → main bằng PR chỉ sau khi MVP hoàn tất, security gates đạt và người dùng duyệt.
- Chỉ thực hiện bước được giao; đổi kiến trúc phải đề xuất ADR mới và xin duyệt.
- Mỗi bước có test, kết quả kiểm tra thực tế và cập nhật STATE.md; không đánh dấu Done khi chưa đạt tiêu chí.
- OS package supply chain: đọc [kế hoạch và handoff](docs/STEP04-os-package-locking-plan.md) trước khi sửa Dockerfile/lock; chỉ tiến tới mốc tiếp theo sau khi kiểm chứng bằng CI. Observed inventory không phải approved input lock.
- Monorepo, hai service triển khai độc lập; chỉ chia sẻ hợp đồng, không chia sẻ business logic.

## Stack và ownership
- services/ingestion-api/: Python, FastAPI, Pydantic, boto3; JWT, validation, rate-limit, SQS producer; 202 chỉ sau SQS ACK.
- services/evidence-worker/: Python, boto3, SHA-256; SQS consumer, retry, idempotency, S3 evidence, DynamoDB index; không HTTP nghiệp vụ.
- contracts/: OpenAPI và JSON Schema versioned; thay đổi tương thích ngược hoặc tăng version.
- infra/terraform/: local/production tách biệt; Docker Compose và https://github.com/aws/aws-emulator.
- policies/opa/, .github/workflows/: security scanning, policy gates, CI ở bước 4.

## Lệnh kiểm tra dự kiến
Chạy khi dependency và file tương ứng đã tồn tại, ghi exit code thực tế.
| Mục | Lệnh |
|---|---|
| Lint | `ruff check services tests` |
| Format | `ruff format --check services tests` |
| Unit | `python -m pytest services/ingestion-api/tests`; `python -m pytest services/evidence-worker/tests` (môi trường riêng) |
| Python security | `bandit -r services/ingestion-api/src services/evidence-worker/src` |
| Secrets | `gitleaks git --redact` |
| FS scan | `trivy fs --scanners vuln,misconfig,secret --exit-code 1 .` |
| Image | `trivy image --exit-code 1 --severity HIGH,CRITICAL <image>` |
| SBOM | `trivy image --format cyclonedx --output sbom.json <image>` |
| Terraform | `terraform -chdir=infra/terraform/environments/local fmt -check -recursive`; init; validate |
| OPA | `opa test policies/opa`; `opa eval --fail-defined --data policies/opa --input tfplan.json 'data.terraform.deny[_]'` (query dự kiến, plan không chứa bí mật) |
| E2E | `python -m pytest tests/integration tests/security tests/e2e` |

## Negative constraints
- Không giao dịch, kết nối sàn, quản lý private key, thêm service thứ ba, Kafka hay service mesh.
- Không AWS thật local/CI; endpoint emulator bắt buộc, fail closed, egress isolation, không credential thật; không tự thay LocalStack.
- Không hardcode credential/secret/token, log JWT/payload nhạy cảm, commit .env/state/plan chứa bí mật.
- Không shared DB; API không S3/DynamoDB; worker không xóa evidence hoặc quản trị IAM.
- Không public port worker/emulator; container multi-stage non-root, read-only khi khả thi.
- Không ACK trước archive/index hoàn tất; không giả định exactly-once hoặc atomic S3/DynamoDB.
- SHA-256 không phải chữ ký hay bất biến; emulator không chứng minh IAM enforcement.
- Không bỏ security gate, tự deploy production hoặc ghi repo ngoài quyền được cấp.
