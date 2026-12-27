# Sổ tay học Sentinel AWS Local
MVP execution-flight-recorder — ADR-001. Đây là giáo trình, không phải nguồn trạng thái vận hành; luôn xem [STATE](../STATE.md), [TASKS](../TASKS.md) và evidence CI.

## Mục lục
1. [STEP 01 — Application](STEP-01-application.md): HTTP, JWT, validation, contract, SQS.
2. [STEP 02 — Distributed systems](STEP-02-distributed-systems.md): at-least-once, idempotency, consistency, recovery.
3. [STEP 03 — Infrastructure](STEP-03-infrastructure.md): Docker Compose, Terraform, emulator, TLS, network.
4. [STEP 04 — DevSecOps](STEP-04-devsecops.md): kế hoạch học, chưa nghiệm thu.

## Cách học
Mỗi chương đọc Objective → Fundamentals → Implementation → Debugging → Verification → Lessons learned. Tự giải thích luồng dữ liệu và chạy command được phép trên emulator disposable. Phân biệt kết quả CI với mục tiêu production. Không sử dụng credential thật hoặc upload .local, state, plan.
