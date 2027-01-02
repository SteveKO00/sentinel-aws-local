# OS Package Acquisition — M1.4 learning journal

02/01/2027. Được liên kết từ STATE và TASKS; đặc tả kỹ thuật và hướng dẫn tiếp quản ở [M1.4 handoff](../STEP04-M1.4-al2023-acquisition.md).

## Objective — Mục tiêu

Tiến từ CAS với dữ liệu tổng hợp sang kiểm chứng RPM thật, nhưng chưa cài đặt OS hoặc publish bundle. Pipeline đỏ vì KMS authorization không có nghĩa CAS bị hỏng; không bỏ gate để làm xanh kết quả tổng.

## Fundamentals — Kiến thức nền

NEVRA giữ cả Epoch, không chỉ tên và version. Checksum trong metadata liên kết repository với bytes; chữ ký RPM liên kết package với khóa được tin cậy. Khóa đi kèm bundle không tự chứng minh nguồn gốc. Repository root lấy qua HTTPS không đồng nghĩa có chữ ký metadata.

## Implementation — Triển khai

Dùng pristine AL2023 base đã pin và SHA-256 của file khóa đo từ bằng chứng M0. Native DNF chỉ resolve 52 additions/1 removal, không install. Download có giới hạn, HTTPS, exact checksum/size. Keyring riêng chỉ nhận khóa từ base. Yêu cầu native signature và payload digest; query header NEVRA. NOKEY và payload tamper là hai phép thử riêng. Báo cáo chỉ là unapproved candidate; package bytes không publish.

## Debugging — Sửa lỗi

Exit code 0 và digest OK không đủ để kết luận package có chữ ký. Negative test không được tính PASS vì Permission denied hay lỗi parse bất kỳ. Trong quá trình viết collector, đã sửa cleanup để không xóa file .partial có sẵn của invocation khác. Test bảo vệ điều này đã chạy. Đây không phải lỗi regression được tìm thấy trong CAS đã nghiệm thu.

## Verification — Kiểm chứng

14/14 offline guard tests, Python compile, shell syntax và YAML parse PASS local. HTTP và native output trong unit test là dữ liệu giả lập có ghi rõ, không phải bằng chứng về native RPM. Docker/CDN acquisition pending CI. Baseline CAS 13, manifest 6, inventory 4 đã PASS trong runs 53248791776/53248791804; STEP03 53248791800 PASS. ZIP 18446608567 đã được đọc thực tế trong phiên này.

## Lessons learned — Bài học

Tính toàn vẹn, nguồn gốc, quyền truy cập và khả năng truy xuất là bốn yêu cầu khác nhau. Phần nào chưa có bằng chứng thì giữ pending. Package acquisition thành công không đủ để đóng MVP hoặc suy ra đã hoàn tất license redistribution review; cũng không sửa được KMS DisableKey của emulator. Đọc docs/STATE.md để biết kết quả CI sau commit.
