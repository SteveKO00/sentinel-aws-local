# STEP 04 — Đề xuất thay đổi danh tính và lưu trữ local

**Tài liệu lịch sử.** Ngày 27/12/2026, chủ dự án chọn triển khai từng phần theo [ADR-002](adr/ADR-002.md). Dùng ADR-002 để xác định phạm vi và thứ tự. ADR-001 vẫn có hiệu lực. Phạm vi chỉ gồm nhánh dev và AWS Emulator. Không sử dụng tài khoản AWS, thêm microservice hoặc triển khai production.

## Vì sao cần quyết định

[Run 52101668334](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52101668334) đã qua 18 kiểm thử OPA, 14 tài nguyên Terraform và 11 kiểm thử E2E. Chuyển policy từ user sang group xử lý hai AWS-0143 nhưng phát sinh hai AWS-0123 mức MEDIUM. Tổng số phát hiện vẫn là năm, trong đó có AWS-0132, AWS-0025 và AWS-0089. Yêu cầu MFA tương tác cho tiến trình tự động sẽ làm hỏng luồng khởi động hiện tại. Không mô phỏng MFA, thêm quyền rộng hay miễn trừ cảnh báo.

## Các phương án ban đầu

1. **Danh tính workload.** Thử hai IAM role tách biệt. Chỉ bootstrap local được assume đúng hai role qua STS nội bộ, không cấp access key dài hạn cho service. Mỗi service chỉ nhận phiên của chính nó. Kiểm tra hết hạn, cấp lại phiên và từ chối nếu thiếu session token. Không đưa thông tin provisioner vào container ứng dụng. OPA phải xác minh cả trust policy, danh tính và policy quyền trước và sau apply. Kiểm thử âm cho nhầm role, principal rộng và quyền thừa.
2. **Khóa mã hóa.** Kiểm tra API KMS qua endpoint HTTPS loopback với CA của emulator trước khi thêm tài nguyên. Thử khóa riêng cho S3 evidence và DynamoDB index, giới hạn quyền quản trị ở provisioner. Với S3, đề xuất thêm cho worker duy nhất kms:GenerateDataKey và kms:Decrypt trên khóa evidence, giới hạn qua S3 và ngữ cảnh mã hóa phù hợp prefix. API vẫn chỉ gửi SQS. Xác nhận cấu hình bằng API, kiểm thử đọc ghi, xử lý trùng và khôi phục. Emulator không chứng minh mã hóa vật lý hoặc thực thi quyền.
3. **Log truy cập S3.** Bucket nhận log riêng, chặn public, dùng SSE-S3 theo tài liệu S3. Chỉ cho dịch vụ gửi log ghi đúng prefix với ràng buộc tài khoản và bucket nguồn. Không ghi log đệ quy. Kiểm tra cấu hình và việc nhận log riêng biệt. Nếu công cụ yêu cầu SSE-KMS hoặc logging cho chính bucket đích, ghi nhận xung đột và giữ gate đỏ cho tới khi có giải pháp được duyệt.

## Điều kiện dừng và quay lui

Mỗi thay đổi thử độc lập trên môi trường dùng một lần. Giữ xác minh TLS, chặn egress, quét đủ sáu image và toàn bộ source. Nếu emulator thiếu API, phiên hết hạn mà không thể làm mới an toàn, hay policy rộng hơn phần được duyệt, dừng thử nghiệm đó, khôi phục cấu hình đã kiểm chứng bằng commit mới và lưu bằng chứng đã che dữ liệu nhạy cảm. Không dùng skip, ignore hay hạ mức quét.

## Vấn đề độc lập về Terraform

Artifact 17973656009 có 5 HIGH trong CLI và 55 HIGH cùng 2 CRITICAL trong provider. Đánh giá bản phát hành đã vá theo từng binary và kiểm thử tương thích S3 Control với TLS trước khi đổi pin. Không dùng insecure hoặc loại provider khỏi scan. Điều kiện nghiệm thu vẫn là toàn bộ pipeline xanh.

## Tài liệu đối chiếu

- [AWS Emulator và giới hạn kiểm thử bảo mật](https://docs.aws.amazon.com/emulator/latest/userguide/security.html)
- [Quyền SSE-KMS và mã hóa bucket nhận log](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingKMSEncryption.html)
- [Bật S3 server access logging](https://docs.aws.amazon.com/AmazonS3/latest/userguide/enable-server-access-logging.html)
- [AWS Emulator issue 56 về S3 Control](https://github.com/aws/aws-emulator/issues/56)
