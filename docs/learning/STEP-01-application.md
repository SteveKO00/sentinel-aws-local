# STEP 01 — Application: Ingestion API (DONE)

## 01 Objective
Tiếp nhận event từ bot/mock client có authentication, validation, contract và ACK queue; không lưu evidence trực tiếp hay giao dịch.

## 02 Fundamentals
- HTTP 202 Accepted = đã nhận để xử lý bất đồng bộ, không phải evidence đã lưu.
- JWT HS256 local xác minh chữ ký và claims exp/iss/aud/sub. sub phải trùng source. JWT không mã hóa payload hay thay TLS.
- JSON Schema = hợp đồng validation data, OpenAPI = hợp đồng API, versioning = tránh breaking changes.
- Rate limit = giới hạn request theo identity, rolling window 60/phút local.
- Queue-first: API và worker scale độc lập; client retry cùng event ID nếu 503 vì outcome enqueue có thể bất định.

## 03 Implementation
- services/ingestion-api: FastAPI, Pydantic, boto3, PyJWT; canonical sorted compact ASCII JSON, 128 KiB, reject duplicate keys/nonfinite.
- SQS SendMessage explicit endpoint/credential giả, fail closed on bad config, SDK one attempt; chỉ 202 sau HTTP 200 + MessageId.
- Docker multi-stage non-root, unit tests mock/Stubber và contract đối chiếu runtime. Không AWS thật.
- Từ thư mục service: `ruff check .`, `ruff format --check .`, `python -m pytest -q --cov=ingestion_api`, `bandit -r src`.

## 04 Debugging
- Run 51887008612: 42 pass/1 fail do JSON Schema thiếu date-time format checker; Trivy 67 HIGH/CRITICAL. Thêm jsonschema[format], vá dependencies, đổi runtime candidate Alpine, kiểm tra non-root.
- Run 51888361065: còn 1 HIGH setuptools CVE-2025-47273. Gỡ pip/setuptools và bundled ensurepip khỏi runtime, không bỏ scanner.
- Lesson: test validation phải có format checker; giảm attack surface bằng bỏ tooling chỉ cần khi build.

## 05 Verification
[Run 51888678227](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51888678227), commit d337c59119b0ea2b0b4392d1ee43826ae97bfae0, 43 passed, line coverage 98%, 8/8 gates: install/lint/format/unit-contract/Bandit/Docker/smoke/Trivy, zero HIGH/CRITICAL in scanned image. Không đồng nghĩa full CI, IAM hay production auth verified. TLS runtime thuộc Step 03; lock dependencies/digest thuộc Step 04.

## 06 Lessons learned
- Vì sao 202 không có nghĩa đã lưu evidence? Queue ACK chỉ chứng minh enqueue, worker xử lý sau.
- Vì sao không log JWT? JWT có thể bị sử dụng lại; log chỉ trạng thái phù hợp, không payload/secret.
- Vì sao test 98% chưa đủ đảm bảo security? Coverage đo code chạy, không chứng minh mọi assertion, integration hoặc threat được kiểm tra.
