# STEP 03 — Infrastructure learning journal

## Run 51979209657 — S3 Control endpoint resolution

- Objective: provision local S3 without real AWS.
- Fundamentals: Terraform provider translates resources into AWS API calls. SDK endpoint rules can add account IDs to hostnames; S3 path style does not control S3 Control.
- Implementation: pin local provider 6.22.0 before S3 Control tagging change in 6.23.0. Keep all security controls.
- Debugging: DNS lookup of account-prefixed loopback failed. Official emulator docs confirm S3 Control limitation; upstream issue #56 reports compatible version. Do not disable TLS or bypass resource checks.
- Verification: previous run failed; new CI pending. Older provider requires security review before release.
- Lessons: validate is not apply; version compatibility must be tested. Question: why not simply set AWS_DISABLE_HOST_PREFIX_INJECTION? S3 Control account prefix is endpoint-rule behavior, not generic host-prefix injection.

Sources: https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51979209657 ; https://github.com/aws/aws-emulator/issues/56 ; https://docs.aws.amazon.com/emulator/latest/userguide/point-sdk-to-emulator.html

## 2026-12-27 — Baseline xanh, nhưng còn TLS ingress (candidate)

- **Objective — Mục tiêu:** hoàn thành yêu cầu HTTPS + JWT của ADR-001, không đánh dấu DONE chỉ vì baseline E2E xanh.
- **Fundamentals — Cơ bản:** TLS mã hóa kết nối và xác minh máy chủ qua chứng chỉ; JWT xác thực người gửi. Hai cơ chế bổ sung nhau. SAN (Subject Alternative Name) chứa định danh DNS/IP mà client xác minh. Self-signed certificate chỉ là trust anchor tạm thời cho local, không phải PKI production.
- **Implementation:** local-up tạo certificate và private key tạm, key 0600 trong .local-tls (không commit, không chia sẻ worker/terraform/test), API chạy host UID/GID khác root, mount read-only; E2E HTTPS với CA/leaf được tin cậy rõ ràng. Host test kiểm tra listener thực, chứng chỉ không tin cậy và plaintext HTTP bị từ chối; internal test xác minh cả API và emulator.
- **Debugging:** CI 51989380839 xanh nhưng test POST dùng URL HTTP; đây là thiếu coverage security, không phải bằng chứng TLS. Không sửa bằng cách bỏ certificate verification, mở port emulator hay thay ADR.
- **Verification:** baseline 9 resources, 4 tests passed, source 4f9bc78e0129676d8101fb8519015244d755cc8f, [run 51989380839](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51989380839). TLS candidate và test restart persistence (dừng service, restart emulator, xác minh S3/DynamoDB/SQS mất tài nguyên, cleanup) chưa có kết quả CI. Emulator không chứng minh IAM enforcement.
- **Lessons learned:** Green CI chỉ chứng minh các assertion hiện có. Câu hỏi: JWT có bảo mật nội dung khi dùng HTTP không? Không; token có thể bị đọc và phát lại. Phải dùng TLS với hostname/certificate verification.

## Run 52050467855 — Host ingress connection refused

- **Objective:** truy cập API qua HTTPS từ mock client trên Linux host mà không phá egress isolation.
- **Fundamentals:** Docker internal bridge không có default route; host vẫn có thể kết nối trực tiếp bridge IP. Port forwarding khác TLS termination: relay chỉ chuyển byte mã hóa, TLS vẫn kết thúc ở API.
- **Implementation (candidate):** host-side Python TCP relay bind riêng 127.0.0.1:8080, target inspected internal bridge, 32 connection slots, local-up/down quản lý lifecycle. Không thêm business service, không đổi emulator, không mở network ngoài.
- **Debugging:** run 52050467855 build/provision/start PASS, host TLS connection refused sau 60 giây; ps hiển thị 8080/tcp, không có host binding. Không đổi internal: true thành false; không skip host test.
- **Verification:** [run 52050467855](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52050467855) FAIL; E2E và restart SKIPPED. Relay chưa kiểm chứng Docker CI. Docker reference: https://docs.docker.com/reference/cli/docker/network/create/#network-internal-mode---internal.
- **Lessons learned:** EXPOSE hoặc port trong compose model không chứng minh host có listener. Test trust boundary từ phía client thật.

## Run 52051152556 — Final acceptance
- Objective: nghiệm thu HTTPS từ host, E2E và persistence.
- Fundamentals: TLS passthrough chuyển byte mã hóa, không terminate; internal bridge không có default route. In-memory emulator không phải durable storage.
- Implementation: host relay bind loopback, API giữ private key riêng, test positive/negative TLS, destructive restart trên runtime disposable.
- Debugging: run 52050467855 host refused do không có published port hiệu lực; relay giải quyết mà giữ internal bridge.
- Verification: [run 52051152556](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52051152556) success, source 2e0777d1d50b1434c5ebd5091d2768a7da15eea9, 9 resources, 7 tests passed (37.49s, 1 warning), host TLS/rejection, restart mất S3/DDB/SQS, cleanup PASS. STEP 03 DONE, IAM enforcement chưa chứng minh.
- Lessons learned: test từ trust boundary thực, không suy luận từ cấu hình. Hỏi: restart local có giữ evidence không? Không; dữ liệu disposable. Production cần durable storage/retention/DR.
