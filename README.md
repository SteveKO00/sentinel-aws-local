# sentinel-aws-local

**Execution Flight Recorder** · Local-first AWS DevSecOps Platform for Security Engineering

Hệ thống nhận sự kiện thực thi giao dịch, lưu bản ghi gốc để đối soát và lập chỉ mục theo nguồn và mã sự kiện. Dự án dùng dữ liệu mô phỏng, không đặt lệnh hay kết nối sàn.

**Nhánh phát triển `dev` · 28/12/2026** — Bước 1–3 đã đạt. Bước 4 còn hai finding IAM MFA trong FS gate và các thử nghiệm chưa hoàn tất. [ADR-001](docs/ARCHITECTURE.md) giữ nguyên kiến trúc nghiệp vụ. [ADR-002](docs/adr/ADR-002.md) đã được duyệt để triển khai từng phần.

[Chạy local](docs/LOCAL_RUNTIME.md) · [Tiến độ và CI](docs/STATE.md) · [Lộ trình](docs/TASKS.md) · [Hướng dẫn cho agent](AGENTS.md)

## 1. Hệ thống đang chạy trên local

Docker Compose chạy hai ứng dụng Python cùng AWS Emulator trong mạng nội bộ. Chỉ API được chuyển tiếp qua HTTPS trên loopback của máy chạy. Terraform tạo tài nguyên trong emulator.

```mermaid
flowchart TD
    C["Mock client"] -->|"POST /v1/events · HTTPS + JWT"| A["Ingestion API"]
    A -->|"Gửi sự kiện hợp lệ"| Q["SQS · sentinel-events"]
    Q -->|"Worker đọc message"| W["Evidence Worker"]
    Q -->|"Vượt giới hạn nhận lại"| L["SQS · sentinel-dlq"]
    W -->|"Lưu nội dung chuẩn hóa"| S["S3 · sentinel-evidence · SSE-KMS"]
    S --- K["KMS · evidence key"]
    S -.->|"Access logging configured · delivery chưa xác minh"| SL["S3 · sentinel-access-logs · SSE-S3"]
    W -->|"Ghi trạng thái và SHA-256"| D["DynamoDB · sentinel-index · SSE-KMS"]
    D --- DK["KMS · index key"]
```

**HTTP 202 nghĩa là SQS đã nhận sự kiện.** Để biết bản ghi đã lưu xong, kiểm tra trạng thái `COMPLETED` trong DynamoDB. API chỉ gửi SQS. Worker có quyền đọc hàng đợi, ghi và đọc evidence cùng chỉ mục; quyền KMS GenerateDataKey/Decrypt được giới hạn theo key, S3 và prefix evidence. Mỗi ứng dụng đang dùng một IAM user và group riêng trong emulator.

## 2. Vòng đời một sự kiện

```mermaid
sequenceDiagram
    participant A as API
    participant Q as SQS
    participant W as Worker
    participant D as DynamoDB
    participant S as S3
    A->>Q: SendMessage
    Q-->>A: ACK
    Note over A: Trả HTTP 202 cho client
    W->>Q: ReceiveMessage
    Q-->>W: Event
    W->>D: Đăng ký PENDING theo source và event_id
    W->>S: Ghi có điều kiện theo key xác định
    W->>D: Chuyển sang COMPLETED
    W->>Q: DeleteMessage
```

- **Gửi trùng** — Cùng định danh và cùng hash được xử lý lặp an toàn. Cùng định danh nhưng khác hash là xung đột. Bản gốc được giữ lại.
- **Worker dừng giữa chừng** — Nếu S3 đã ghi còn chỉ mục ở `PENDING`, lần nhận sau có thể đối chiếu bản ghi và hoàn tất chỉ mục. Queue hiện đặt visibility timeout 120 giây và `maxReceiveCount = 3`.
- **Giới hạn local** — Kiểm thử khởi động lại emulator xác nhận dữ liệu SQS, S3 và DynamoDB bị xóa. SHA-256 hỗ trợ đối soát. Chưa có bằng chứng về lưu trữ bất biến hoặc thực thi đầy đủ quyền AWS.

## 3. Kiến trúc đích đã duyệt theo ADR-002

**Các nhánh dưới đây là kế hoạch.** Mỗi service tự chọn cách nhận thông tin xác thực theo môi trường. Không thêm microservice cấp credential.

```mermaid
flowchart TD
    A["Ingestion API"] --> AP["Provider riêng của API"]
    W["Evidence Worker"] --> WP["Provider riêng của Worker"]
    subgraph LC["Local và CI · cần kiểm chứng STS"]
        AR["Phiên role API · chỉ gửi SQS"]
        WR["Phiên role Worker · SQS, S3, DynamoDB"]
    end
    AP --> AR
    WP --> WR
    subgraph PROD["Production · thiết kế tương lai"]
        EA["EKS Pod Identity · API"]
        EW["EKS Pod Identity · Worker"]
    end
    AP -.-> EA
    WP -.-> EW
```

| Hạng mục | Đang có trên dev | Hướng đã duyệt |
|---|---|---|
| Danh tính | Bootstrap tạo access key local | Thử STS, kiểm tra hết hạn và cấp lại phiên |
| Bảo vệ dữ liệu | S3 Versioning, SSE-KMS (CI verified), DynamoDB PITR + SSE-KMS (CI verified) | Kiểm chứng phục hồi |
| Audit | Hash, chỉ mục, S3 Access Logging cấu hình đã kiểm chứng CI | Kiểm chứng log delivery; CloudTrail và CloudWatch cho production |
| Vận hành | Health check, retry, DLQ, kiểm thử phục hồi | Đo backlog, độ trễ, lỗi, thử replay và đối soát |
| Lưu giữ | Dữ liệu local dùng một lần | Đánh giá S3 Object Lock và khôi phục trên production khi được duyệt riêng |

## 4. Kiểm chứng qua GitHub Actions

```mermaid
flowchart TD
    P["Thay đổi mã trên dev"] --> U["Ruff, Pytest và Bandit"]
    P --> G["Gitleaks"]
    P --> T["OPA, Terraform plan và apply"]
    T --> E["TLS, E2E và cô lập mạng"]
    E --> V["Trivy, SBOM và kiểm tra restart"]
    U --> R["Tổng hợp kiểm tra bắt buộc"]
    G --> R
    V --> R
```

[Run 52233987425](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52233987425) trên `8fa3f13` đạt 36/36 OPA, 17 tài nguyên và 12/12 E2E; AWS-0132 và AWS-0025 không còn được báo. Hai binary Terraform đã đạt 0 HIGH/CRITICAL riêng lẻ trong [run 52256196808](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52256196808). [Run 52261345460](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52261345460) xác nhận image rebuild kết hợp và đủ sáu image đạt 0 HIGH/CRITICAL, 36 OPA và 12 E2E. Local mặc định vẫn dùng baseline; CI dùng Compose override đã kiểm chứng. [Run 52310811160](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52310811160) xác nhận 54 OPA, 23 resources, 12 E2E, logging runtime 6/6, 0 HIGH/CRITICAL trên sáu image và AWS-0089 không còn. Bucket log riêng SSE-S3, versioning, public block và scoped policy đã kiểm chứng cấu hình; actual delivery chưa quan sát trong 30 giây. FS gate còn hai AWS-0123. Xem [nhật ký bằng chứng](docs/STATE.md) để lấy kết quả mới hơn. Chỉ mở PR vào `main` sau khi đạt tiêu chí MVP và có phê duyệt.

## 5. Tiếp tục ở phiên mới

Bắt đầu từ [AGENTS.md](AGENTS.md), đọc [quyết định kiến trúc](docs/adr/ADR-002.md) và đối chiếu [công việc còn mở](docs/TASKS.md) với GitHub Actions trên `dev`. Nếu commit gần nhất chỉ sửa tài liệu, tìm run của lần đổi mã gần nhất.
