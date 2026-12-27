# Architecture Blueprint — execution-flight-recorder
ADR-001 | v1.0 | Approved | Local-first | Microservices Monorepo
Repository: SteveKO00/sentinel-aws-local. Development: dev; production branch: main.
Hệ thống thu thập, lưu trữ và kiểm tra tính toàn vẹn sự kiện thực thi giao dịch phục vụ audit và điều tra sự cố. Không giao dịch, kết nối sàn hay quản lý private key.

> [ADR-002](adr/ADR-002.md) đã được duyệt ngày 27/12/2026. Sơ đồ dưới đây là nền tảng ADR-001. Xem [README](../README.md) để phân biệt luồng hiện tại và kiến trúc đích, [STATE](STATE.md) để kiểm tra bằng chứng.

## 1. Sơ đồ kiến trúc
```mermaid
flowchart TD
    subgraph TB0["TB0 - External / Untrusted"]
        C["Trading Bot / Mock Client"]
    end
    subgraph TB1["TB1 - Application Layer"]
        A["Service A · Ingestion API · FastAPI"]
        B["Service B · Evidence Worker · Python"]
    end
    subgraph TB2["TB2 - AWS Emulator"]
        Q["SQS - Event Queue"]
        DLQ["SQS - Dead Letter Queue"]
        S3["S3 - Evidence Archive"]
        DB["DynamoDB - Event Index"]
    end
    subgraph TB3["TB3 - DevSecOps Pipeline"]
        CI["GitHub Actions"]
        OPA["OPA Policy Gate"]
        TF["Terraform"]
        CI --> OPA --> TF
    end
    C -->|"HTTPS + JWT"| A
    A -->|"HTTP 202"| C
    A -->|"SendMessage"| Q
    Q -.->|"Async / Polling"| B
    Q -.->|"Redrive"| DLQ
    B -->|"Conditional Write"| DB
    B -->|"Archive + SHA-256"| S3
    TF -.->|"Provision"| TB2
    classDef service fill:#164e63,stroke:#0891b2,color:#fff
    classDef storage fill:#713f12,stroke:#ca8a04,color:#fff
    classDef security fill:#14532d,stroke:#16a34a,color:#fff
    class A,B service
    class Q,DLQ,S3,DB storage
    class CI,OPA,TF security
```
| Service | Trách nhiệm | Stack |
|---|---|---|
| ingestion-api | Xác thực, chuẩn hóa, tiếp nhận event | FastAPI, Pydantic, boto3 |
| evidence-worker | Xử lý và lưu evidence | Python, boto3, SHA-256 |

Queue-first, async, independent deployment, không shared DB. Dùng [aws/aws-emulator](https://github.com/aws/aws-emulator), không LocalStack, không tài khoản AWS thật local/CI. Trust boundaries là ranh giới logic, không mặc nhiên chứng minh isolation.

## 2. Monorepo mục tiêu
```text
sentinel-aws-local/
  AGENTS.md
  services/
    ingestion-api/
      src/
      tests/
      Dockerfile
      pyproject.toml
    evidence-worker/
      src/
      tests/
      Dockerfile
      pyproject.toml
  contracts/
    openapi.yaml
    event-v1.schema.json
  infra/terraform/
    modules/
    environments/local/
    environments/production/
  policies/opa/
  tests/integration/
  tests/security/
  tests/e2e/
  scripts/
  .github/workflows/
  docs/
    ARCHITECTURE.md
    STATE.md
    TASKS.md
    threat-model.md
    adr/
  docker-compose.yml
  .env.example
  Makefile
  README.md
```
Mỗi service có dependency, image, unit test và deployment riêng; chỉ chia sẻ contract, không business logic. Đây là cấu trúc mục tiêu, không phải inventory hiện tại.

## 3. Contract và security
| Thành phần | Thiết kế |
|---|---|
| REST | POST /v1/events |
| Response | 202 chỉ sau SQS ACK |
| Schema | Versioned JSON Schema |
| Fields | event_id, source, event_type, timestamp, trace_id, schema_version, payload |
| Delivery | At-least-once |
| Consistency | Eventual |
| Failure | Retry, backoff, DLQ |
| Auth | JWT signature, issuer, audience, expiry; source binding |
| Service-to-service | AWS SigV4 qua SQS, không HTTP trực tiếp |
| Idempotency | DynamoDB conditional write theo source + event_id |
| Integrity | SHA-256 trên event chuẩn hóa |
| Rate limit | 60 request/phút/client local; production gateway |
| Container | Multi-stage, non-root, read-only |
| Secrets | Environment injection, không hardcode |
| Network | Worker/emulator không public port |
| Policy | OPA kiểm tra Terraform plan |

Worker PENDING → COMPLETED, deterministic S3 key, kiểm tra hash, ACK sau hoàn tất; cùng ID khác hash là conflict.
### IAM hiện tại theo ADR-001
- ingestion-api: chỉ sqs:SendMessage trên queue; không S3, DynamoDB, IAM.
- evidence-worker: sqs:ReceiveMessage, DeleteMessage, ChangeMessageVisibility trên queue; s3:PutObject/GetObject trên prefix; dynamodb:GetItem/PutItem/UpdateItem trên table. Không s3:DeleteObject, IAM, quản trị.
- Terraform provisioner identity tách runtime.
- Emulator không chứng minh IAM/resource policy enforcement; OPA kiểm tra tĩnh, không runtime. Xác minh theo version pin.

## 4. Trade-off
ledger-guard phức tạp transaction consistency; signer-sentinel phức tạp KMS/key management; chọn execution-flight-recorder vì MVP event-driven audit vừa sức.
Hai service cô lập quyền, scale độc lập, giảm blast radius, lỗi archive không trực tiếp gián đoạn API. Đổi lại duplicate, eventual consistency, tracing. Không service thứ ba, Kafka, service mesh.

| Local/CI | Production mục tiêu |
|---|---|
| Docker Compose | EKS |
| Emulator SQS | SQS + DLQ |
| Emulator S3 | S3 + Object Lock |
| Emulator DynamoDB | DynamoDB + PITR |
| Emulator credential | EKS Pod Identity |
| Local JWT issuer | OIDC IdP |
| In-memory rate-limit | API Gateway + WAF |
| Structured logs | OpenTelemetry + CloudWatch |
| Local Terraform state | S3 remote state |
| Local images | ECR |

Business logic giữ nguyên, đổi infrastructure/identity/config. Restart emulator đã được kiểm chứng làm mất dữ liệu local. Kiểm tra tương thích Terraform và API theo phiên bản, pin version, smoke test, kiểm chứng IAM/Object Lock trên AWS thật trước production khi được duyệt. SHA-256 không đảm bảo bất biến.

## 5. Roadmap
1. Ingestion API + contract.
2. Evidence Worker.
3. Infrastructure + local runtime.
4. DevSecOps CI và thử nghiệm có điều kiện theo ADR-002.

Phần mở rộng sau MVP gồm danh tính nâng cao, bảo vệ dữ liệu, quan sát và phục hồi, thiết kế production.
Xem [TASKS.md](TASKS.md), [STATE.md](STATE.md). Chi phí tài nguyên AWS local/CI mục tiêu 0 USD, không gồm máy chạy/runner.
