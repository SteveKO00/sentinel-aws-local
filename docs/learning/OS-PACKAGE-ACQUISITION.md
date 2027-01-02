# OS Package Acquisition — M1.4 learning journal

02/01/2027. Đặc tả ở [handoff](../STEP04-M1.4-al2023-acquisition.md), kết quả mới ở [acceptance](../STEP04-M1.4-acceptance.md), sửa lỗi ở [CI fixes](../STEP04-M1.4-ci-fixes.md). Các kết quả dưới đây thay thế trạng thái pending của phiên bản đầu, không làm thay đổi Definition of Done toàn MVP.

## Objective — Mục tiêu

Tiến từ CAS với dữ liệu tổng hợp sang xác minh RPM thật, nhưng chưa cài OS hoặc publish bundle. Pipeline đỏ vì KMS authorization không có nghĩa CAS bị hỏng; không bỏ gate để làm xanh kết quả tổng.

## Fundamentals — Kiến thức nền

NEVRA giữ Epoch, không chỉ tên/version. Repository checksum gắn metadata với package bytes; native signature gắn package với khóa tin cậy. Public key đi kèm candidate không tự chứng minh nguồn gốc. repomd.xml lấy qua HTTPS không đồng nghĩa có chữ ký metadata. SHA256 của public key là dữ liệu công khai, không phải private key hay API credential.

## Implementation — Triển khai

Pristine AL2023 base pin digest và hash khóa đo từ M0. DNF chỉ resolve đúng52 additions/1 removal, không install. Downloader giới hạn bytes, HTTPS exact authority, content-address digest/size. Canonicalize đúng grammar blobstore vendor rồi ràng buộc hash trong URL với checksum repository, không cho traversal tùy ý. Keyring riêng chỉ nhận khóa từ pristine base. Require native signature và payload digest, query header NEVRA. NOKEY và payload tamper là hai phép thử riêng. Báo cáo acquisition là unapproved candidate, package bytes không publish.

## Debugging — Ba lỗi đã sửa

Non-root DNF tạo cache ở /var/tmp trước khi cho override: thêm tmpfs giới hạn, không chuyển root hay bỏ read-only. Native Sack mở hawkey.log nhưng parent chưa có: tạo private cache/persist/logs. Repo trả RPM từ blobstore thay vì /core: xác minh mẫu URL vendor rồi hỗ trợ đúng grammar, không mở rộng host hoặc bỏ checksum. Mỗi sửa dựa trên CI thất bại và artifact đã đọc.

Downloader cleanup cũng có regression test để không xóa file .partial có sẵn nếu exclusive create thất bại. Đây là lỗi được phát hiện lúc viết collector, không phải lỗi đã quan sát trong CAS cũ.

## Verification — Bằng chứng thật

[CI53267699176](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699176), source3d4d592: M0 4/4, manifest6/6, CAS13/13, acquisition guards17/17 và acquisition native đều PASS. Artifact18452867961 tải/đọc thực tế,52 RPM,29,638,296 bytes; checksum/header/signature khớp, signer ID d832c631, unknown-key NOKEY và payload sửa bị từ chối. Installed inventory unchanged. approved_lock=false, transaction_replayed=false, repository_metadata_signature_verified=false được giữ đúng.

MVP phát hiện thêm Gitleaks generic-api-key tại hằng KEY_SHA256. [Diagnostic53268040991](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53268040991) xác định commit/file/line, đối chiếu source và hash khóa công khai trong evidence: đây là false positive theo ý nghĩa dữ liệu. Không tự thêm ignore, allowlist hoặc đổi scanner/history. Gate vẫn đỏ, cần quyết định chính sách cụ thể. Đổi tên biến hiện tại không xóa finding ở lịch sử Git. [Phân tích](../STEP04-public-key-digest-finding.md).

## Lessons learned — Bài học

Tính toàn vẹn, nguồn gốc, phân quyền và khả năng truy xuất là những yêu cầu khác nhau. Native RPM acquisition thành công không đủ chứng minh package đã được phê duyệt, license redistribution review, offline replay hay reproducible image. Chẩn đoán false positive phải có vị trí và bằng chứng; không thể coi mọi cảnh báo là lỗi thật hoặc im lặng bỏ qua chúng. Giữ source of truth trong STATE/TASKS và lưu cả các thất bại để agent sau không lặp lại đường thử đã biết.
