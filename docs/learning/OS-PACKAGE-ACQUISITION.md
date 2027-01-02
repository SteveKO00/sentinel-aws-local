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

## 02/01/2027 · Từ RPM đã tải đến lần đọc CAS độc lập và kiểm tra Alpine

**Mục tiêu.** Xử lý đúng cảnh báo đã được duyệt, kiểm tra lại RPM khi mất kết nối mạng và xác minh từng gói Alpine quan sát ở M0.

**Nguyên lý.** Fingerprint Gitleaks xác định một vị trí trong lịch sử. Cần kiểm tra cả nội dung dòng tại chính commit đó. Descriptor ràng buộc đồng thời manifest và archive. Chữ ký native còn cần nguồn khóa tin cậy bên ngoài archive. Trên Alpine, trường C của APKINDEX và SHA-256 toàn file phục vụ hai phép so sánh riêng.

**Triển khai.** 3ed31af kiểm tra fingerprint, dòng gốc và hai commit giả lập. d7792fa tạo USTAR cố định từ acquisition, nhập CAS rồi xác minh từ container mới không có mạng. bf757da kiểm tra hai cặp index Alpine trước khi chọn APK. Cả hai verifier chỉ lấy khóa từ base đã ghim digest.

**Gỡ lỗi.** Kiểm thử wrapper phát hiện cấu hình tmpfs được lặp khi thêm container thứ hai. Đã dùng chung hàm run_isolated và giữ nguyên guard. Lần chạy Alpine đầu dừng vì busybox-binsh ghi noarch trong .PKGINFO, còn index đã ký và DB ghi x86_64. Đã đọc trực tiếp cả hai phiên bản, tách trường và buộc đúng cặp kiến trúc. Khi thử sửa APK, làm hỏng gzip chỉ chứng minh lỗi định dạng. Nén lại payload đã sửa, giữ nguyên control và signature giúp xác nhận lỗi toàn vẹn native cụ thể.

**Kiểm chứng.** Gate secrets PASS trong 53282857167. Run 53283235411 xác minh lại 52 RPM từ CAS, 48/48 test, artifact 18459253600. Run 53283719825 xác minh 8/8 và 10/10 APK, 9/9 test mỗi job, artifact 18460460546 và 18458989941. [Đối chiếu ZIP và báo cáo](../STEP04-M1.4-vendor-evidence.md).

**Bài học.** Chọn phép thử âm có kết quả đặc trưng. Từ chối vì thiếu khóa, sai chữ ký, sai digest và lỗi đọc file là các kết quả khác nhau. Cùng một báo cáo trên Cloud và CI vẫn chưa chứng minh cài đặt offline hoặc khả năng khôi phục lâu dài.

**Regression.** Đã đọc bốn ZIP 18461750988, 18460334586, 18462285247 và 18461566638 của các run 53282857167, 53282857164, 53283235366 và 53283719806. Cả bốn đều có 6 scan, 6 SBOM, 0 HIGH/CRITICAL trên image, 2 AWS-0123 ở filesystem và 30/36 kiểm tra Worker đạt. Đối chiếu từng kết quả với worker_evidence.EXPECTED cho thấy cùng ba lần DisableKey thành công và ba thay đổi trạng thái ngoài dự kiến. Các workflow STEP03 đều đạt. [STATE](../STATE.md#follow-up-regression) liên kết từng commit và run.
