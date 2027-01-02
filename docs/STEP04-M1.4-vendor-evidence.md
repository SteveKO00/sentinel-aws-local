# STEP 04 · Kiểm chứng bundle AL2023 và các APK Alpine

Ngày 02/01/2027. Phạm vi là M1 trong [kế hoạch OS](STEP04-os-package-locking-plan.md). Mọi thử nghiệm chỉ dùng dữ liệu công khai, không chạy cài đặt. Các gói đã xác minh chưa được duyệt làm đầu vào build.

## AL2023 · Đọc lại từ CAS khi không có mạng

[Run 53283235411](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283235411) trên `d7792fa38a71b388f5e9178ca75bf32f9c2b74df`, job 165010556242, đã PASS. Đã tải [artifact 18459253600](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283235411/artifacts/18459253600) và kiểm tra đủ ba file. `identity.txt` ghi đúng commit và image. `acquisition.json` trùng từng byte với báo cáo [M1.4a](STEP04-M1.4-acceptance.md). `bundle-evidence.json` trùng từng byte với báo cáo khi chạy offline tại Cloud.

| Dữ liệu | SHA-256 |
| --- | --- |
| ZIP bằng chứng CI | `48d910fc31d14d8605bfee3e248b3bf188db3955f62f7d656d95a36a93974992` |
| Manifest | `73fec1eab09210c34b000a7ecdc6c199bbb2f912b31b48f0a57efd2f377a8eb4` |
| USTAR, 38.666.240 byte | `7561ae9cd2235b9630c3f68293152d5c999a85e828eccbde0e3654ab46e3279e` |
| Descriptor | `70c7119c709993f1d4b582e26c59bde4a5fbb61aaa64c5238d86d640079b197e` |

### Nguồn đối chiếu

1. Tải lại ZIP M0 18446608567 và M1.4a 18452867961. Đối chiếu SHA-256 với [quan sát M0](../scripts/al2023-observed-transaction.json) và [báo cáo M1.4a](STEP04-M1.4-acceptance.md). Lấy hai inventory từ M0, tách gpg-pubkey và aws-emulator. Đối chiếu 105 gói ban đầu, 52 gói thêm, một gói bỏ và 156 gói dự kiến sau giao dịch.
2. Tải lại từng RPM, mirror.list, repomd.xml và primary.xml.gz từ đúng URL CDN, dùng HTTPS qua proxy Cloud, kiểm tra kích thước và SHA-256 theo M1.4a. Lấy bản sao khóa công khai 1.825 byte từ image AL2023 ghim digest. So sánh với hash khóa M0. Giai đoạn DNF trên GitHub vẫn dùng kết nối trực tiếp và chính sách URL hiện hành.
3. Tạo mốc đối chiếu bên ngoài quy trình CI từ các dữ liệu trên. Sắp xếp file theo tên, USTAR không nén, không ghi thư mục, mode 0400, uid/gid và mtime bằng 0. JSON theo hàm canonical của manifest. Đối chiếu bản local với mốc này bằng so sánh byte của cả archive, manifest và descriptor. Chỉ ghim digest descriptor thí nghiệm trong [script kiểm chứng](../scripts/al2023_bundle.py). Thay đổi đầu vào cần điều tra riêng, không tự cập nhật mốc khi chạy.
4. CI thực hiện lại acquisition rồi chạy hai container mới với `--network none`, non-root, root filesystem chỉ đọc. Container đầu tạo candidate và nhập CAS sau khi kiểm tra descriptor. Container sau chỉ nhận CAS, hai file điều khiển cùng mã và quan sát chỉ đọc. Thư mục tải, archive nguồn, keyring và staging trước đó đều nằm ngoài mount này.

### Kết quả và giới hạn

56 thành viên gồm 52 RPM (29.638.296 byte), ba file metadata và một khóa công khai. Trường nguồn khóa chỉ mô tả đúng file khóa trên base. Verifier không mở đường dẫn do manifest chỉ định. Nó khởi tạo RPM DB mới, chỉ import khóa từ pristine base, kiểm tra lại 52 chữ ký, payload digest, signer ID d832c631 và NEVRA. Keyring trống bị từ chối với NOKEY. Payload sửa bị từ chối bởi native digest. Inventory đã cài giữ nguyên. Test M0 4/4, manifest 6/6, CAS 13/13, acquisition 17/17 và bundle 8/8 đạt.

`approved_lock`, `transaction_replayed`, `repository_metadata_signature_verified` và `durable_storage` đều false. Digest độc lập với lần chạy CI chỉ giúp phát hiện thay đổi so với thí nghiệm trước. Chưa có phê duyệt lock hoặc chứng thực độc lập của nhà phát hành đối với metadata AL2023. CAS nằm trên cùng runner và bị dọn khi kết thúc. Chưa thử khôi phục từ bản sao lưu.

## M1.4b · Alpine Python và Terraform

[Run 53283719825](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283719825) trên `bf757dae4080d53fe210a1eb96eac500271ba5fe`. Hai job PASS, mỗi job chạy 9/9 guard test. Đã tải, mở và so sánh từng báo cáo JSON với lần thu thập riêng trên Cloud. Cả hai trùng từng byte, kể cả SHA-256 từng APK và index.

| Base | Job / artifact | APK | Tổng byte APK | SHA-256 ZIP bằng chứng |
| --- | --- | ---: | ---: | --- |
| Python 3.25, apk-tools 3.0.12-r0 | 165012097249 / [18460460546](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283719825/artifacts/18460460546) | 8/8 | 2.037.459 | `3a616ca2de0f846732701fb77ad99733899f72da5a4cf635087407180222f469` |
| Terraform 3.24, apk-tools 3.0.9-r0 | 165012097479 / [18458989941](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283719825/artifacts/18458989941) | 10/10 | 3.561.222 | `71af7c3ee745b0c06aca3a0e0d6b42914bd7596dca0754247ba1ce1d53da8bdd` |

[Collector](../scripts/alpine_acquisition.py) lấy đúng hai index main và community của mỗi nhánh. Không theo redirect, không tìm ở nhánh khác. [Verifier](../scripts/verify-alpine-inputs.sh) chạy trong từng base ghim digest, không có mạng, chỉ dùng khóa `6165ee59.rsa.pub` sau khi kiểm tra hash theo M0. Cả bốn index đều qua apk verify trước khi được đọc. Keyring trống bị từ chối cho cả bốn index và một APK mỗi nhánh.

Với từng [gói quan sát ở M0](../scripts/alpine-observed-upgrades.json), kiểm tra phiên bản ban đầu, tên, phiên bản mới, kiến trúc index và định danh C. Kiểm tra độ dài và chữ ký native của file tải. Dùng apk index trên từng file để đọc lại thông tin native và so với bản ghi đã ký. C là định danh APK v2. SHA-256 toàn file được tính riêng. Thử sửa payload một APK mỗi nhánh và nén lại thành gzip hợp lệ, giữ nguyên chữ ký và control. Cả hai lần apk verify đều báo `v2 package integrity error`. Kiểm tra DB đã cài trước và sau mỗi lần chạy.

### Sai khác kiến trúc đã kiểm tra

Lần chạy đầu tại Cloud từ chối cả hai nhánh ở bước đối chiếu header. Kiểm tra trực tiếp .PKGINFO xác nhận busybox-binsh 1.38.0-r13 và 1.37.0-r35 đều ghi noarch. Index nhà phát hành và inventory M0 ghi x86_64. Báo cáo lưu riêng header_arch và identity.arch. Gói này phải có đúng cặp noarch/x86_64 trên phiên bản đã ghi. Các gói còn lại phải có x86_64 ở cả hai trường. Tên, phiên bản, định danh C và độ dài vẫn phải khớp.

### Phần chưa đạt

Đây là tập nâng cấp quan sát từ M0. Chưa xác nhận solver offline, mọi dependency hoặc kết quả cài đặt. Chưa tạo hai CAS Alpine, chưa chốt descriptor/lock và chưa xử lý vòng đời index thay đổi. Không gộp hai nhánh dù một số phiên bản giống nhau. CI chỉ lưu báo cáo 14 ngày, không tải lên package hay khóa. Trước khi tiến M2 cần đánh giá lưu trữ, quyền phân phối, phê duyệt đầu vào độc lập và diễn tập khôi phục theo [đề xuất lưu trữ](STEP04-os-package-storage-proposal.md).
