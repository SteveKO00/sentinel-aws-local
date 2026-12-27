# STEP 02 — Distributed systems: Evidence Worker (DONE)

## 01 Objective
Consume SQS, archive immutable-by-convention evidence, index và ACK sau thành công. Không có HTTP nghiệp vụ, không shared DB, không xóa evidence.

## 02 Fundamentals
- At-least-once: message có thể giao lại; không giả định exactly-once.
- Idempotency: lặp cùng source + event_id và hash không tạo logical evidence thứ hai.
- Eventual consistency: API ACK sớm, evidence/index xuất hiện sau; S3 và DynamoDB không atomic.
- Conditional write tránh overwrite/race; PENDING → COMPLETED; SHA-256 xác minh integrity, không phải chữ ký/immutability.
- Visibility timeout: tạm ẩn message; retry/backoff; DLQ cho lỗi vĩnh viễn.

## 03 Implementation
- DynamoDB composite identity source/event_id; conditional reservation, consistent read, conflict khi hash khác.
- S3 deterministic key hash JSON array identity, IfNoneMatch=*; GetObject xác minh bytes và sha256; conditional completion; DeleteMessage chỉ sau archive/index.
- 20s long polling, visibility 120s, bounded retry 5–900s. Không delete invalid/conflicting message, redrive infrastructure Step 03.
- Unit test dùng mock/Stubber, schema snapshot khớp contract; `python -m pytest -q --cov=evidence_worker` từ service directory.

## 04 Debugging
Run 51890554039: 25 tests PASS, nhưng Ruff lint unused import và format 3 files FAIL. Sửa theo diff formatter; không bỏ gate. Unit test không chứng minh emulator conditional write semantics; phải chạy integration sau.

## 05 Verification
[Run 51891354052](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51891354052), commit 180242d723ceae4a0a5812b55c026491c0ca9828; 25 passed, line coverage 77%, 8/8 gates, Bandit 0 findings, Trivy zero HIGH/CRITICAL. [Run 51989380839](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51989380839) sau đó chứng minh real emulator duplicate/conflict/DLQ/PENDING recovery và S3 conditional rejection. Không claim runtime IAM, Object Lock hay exactly-once.

## 06 Lessons learned
- Crash sau S3 trước index thì sao? Message chưa ACK sẽ retry, PENDING record và deterministic key cho phép kiểm chứng archive trước completion.
- ID trùng, hash khác thì sao? Conflict; không overwrite, không ACK; redrive theo policy.
- SHA-256 khác chữ ký thế nào? Hash xác minh thay đổi nội dung, không tự chứng minh nguồn gốc.
