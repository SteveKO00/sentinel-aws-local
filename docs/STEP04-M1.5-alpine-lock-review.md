# M1.5 · Hồ sơ review đầu vào Alpine

Ngày 02/01/2027 · [Mã d022c71](https://github.com/SteveKO00/sentinel-aws-local/commit/d022c71c6f895f9b9ce6f2159a4494f333c9cc18) · linux/amd64 · **Chờ duyệt riêng từng họ**.

Hai bản đề xuất đã qua kiểm tra byte, nguồn khóa, chữ ký, danh tính và khôi phục offline. Chưa có quyết định phê duyệt sử dụng trong build. Dockerfile hiện hành vẫn dùng giao dịch cũ. Không thay IAM hoặc phiên bản emulator.

## Hai bộ đầu vào cần review

| Đặc tính | Alpine Python | Alpine Terraform |
| --- | --- | --- |
| Nhánh và máy chủ | v3.25 trên cdn.alpinelinux.org | v3.24 trên dl-cdn.alpinelinux.org/alpine |
| Image gốc | python:3.13-alpine | hashicorp/terraform:1.17.3 |
| Digest base | `sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e` | `sha256:6d6999dfef9c3b8c2e2b34bd13cd8c5f856b17565933d505c62add4893891a0f` |
| Phạm vi dự kiến | API, Worker, integration và bootstrap | Terraform gốc và combined |
| Inventory gốc → dự kiến | 29 → 29, thay phiên bản 8 gói | 39 → 39, thay phiên bản 10 gói |
| APK / tổng byte APK | 8 / 2.037.459 | 10 / 3.561.222 |
| USTAR | 11 file, 5.109.760 byte | 13 file, 6.625.280 byte |
| Manifest | [Python](../locks/os/candidates/alpine-python/manifest.json) | [Terraform](../locks/os/candidates/alpine-terraform/manifest.json) |
| Descriptor | [Python](../locks/os/candidates/alpine-python/descriptor.json) | [Terraform](../locks/os/candidates/alpine-terraform/descriptor.json) |

Mỗi archive chứa các APK gốc, hai APKINDEX.tar.gz đã ký của main và community, cùng bản sao khóa công khai của base. Manifest và descriptor đặt ngoài archive. Manifest schema 2 giữ đầy đủ inventory trước và sau dự kiến, URL nguồn, kích thước và SHA-256 từng file, định danh C của APKINDEX, kiến trúc index, kiến trúc header và tên file khóa. Descriptor schema 1 ràng buộc base, platform, họ, manifest và archive.

| SHA-256 | Alpine Python | Alpine Terraform |
| --- | --- | --- |
| Descriptor cần duyệt | `c6e675b576df90ebf6f26c93b3542f8dc7f56937da76ffb0a03d279dcf6ad071` | `fd1d69b80932a56095f92ef3665b2b245cb1952fd1cafcf1669fa79b4e2e99f9` |
| Manifest | `758edf5a2c4638268ef589d43ac4b3fe486e634ba9115b1cb6d9de5dc7623df6` | `7e2b5daa5450567770918ee98456e1609cdfd2a6cf315fd755d4998c8984f0e9` |
| Archive | `d1fd924841192fe7de2850727f683358069b4b203f9038f996d45d06f5780a35` | `128b9ce17962c141275ccb3228583e95d2fa33308cea611693fd27ce038cea5a` |

## Giao dịch dự kiến

| Gói | Python | Terraform |
| --- | --- | --- |
| apk-tools, libapk | 3.0.12-r0 → 3.0.15-r0 | 3.0.9-r0 → 3.0.15-r0 |
| busybox, busybox-binsh, ssl_client | 1.38.0-r9 → 1.38.0-r13 | 1.37.0-r31 → 1.37.0-r35 |
| musl, musl-utils | 1.2.6-r7 → 1.2.6-r9 | 1.2.6-r3 → 1.2.6-r5 |
| sqlite-libs | 3.54.1-r0 → 3.54.1-r2 | Không thuộc giao dịch |
| libcrypto3, libssl3 | Không thuộc giao dịch | 3.5.9-r0 → 3.5.10-r0 |
| zlib | Không thuộc giao dịch | 1.3.2-r1 → 1.4-r0 |

Không thêm hoặc xóa tên gói. Hai bản busybox-binsh ghi noarch trong .PKGINFO và x86_64 trong index đã ký. Mọi header khác phải là x86_64. Gói ảo .python-rundeps 20261216.025242 noarch phải giữ nguyên trong inventory Python và không được làm tên file. Giữ nguyên quy tắc định danh của manifest v1.

Một lần mô phỏng bổ sung trên Cloud dùng `apk --no-cache --no-network --keys-dir /tmp/trust --repositories-file /verify/repositories upgrade --simulate` trong từng base chỉ đọc, không có mạng. Hai repository được dựng trong thư mục tạm từ các thành viên CAS đã xác minh theo đúng main/community và x86_64. Kết quả chọn đúng 8 và 10 nâng cấp trên, checksum DB đã cài giữ nguyên. **apk cảnh báo preupgrade có thể làm mô phỏng thiếu tin cậy** vì chính apk-tools được nâng cấp. Cần thực hiện giao dịch thật và so sánh inventory trong bước thử cài đặt offline sau này.

## Cách đối chiếu độc lập

1. Mở [bằng chứng M1.4](STEP04-M1.4-vendor-evidence.md). M0 18446608567 cung cấp inventory và hash khóa. M1.4b cung cấp hai báo cáo gốc từ [Python 18460460546](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283719825/artifacts/18460460546) và [Terraform 18458989941](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283719825/artifacts/18458989941).
2. [Generator](../scripts/generate-alpine-candidate.py) kiểm tra SHA-256 các ZIP đã ghi nhận trước đó, so từng byte đầu vào tải riêng qua HTTPS với kích thước và digest tương ứng. Lấy khóa trực tiếp từ image ghim digest, so với M0. Chạy lại generator trong thư mục đích mới cho kết quả trùng byte. Generator chỉ tạo JSON ở thư mục chưa tồn tại, không chạy trong build hoặc restore.
3. [Verifier](../scripts/alpine_cas.py) ghim riêng digest descriptor thí nghiệm trong Git. CI tải lại các file từ CDN, kiểm tra native và yêu cầu khớp cả manifest và descriptor trước khi sao lưu. Nếu CDN thay đổi index hoặc mất APK, quá trình chuẩn bị phải dừng. Không tự đổi phiên bản, index hoặc digest. Dùng bản sao lưu đã giữ để khôi phục.
4. Kiểm tra khóa `alpine-devel@lists.alpinelinux.org-6165ee59.rsa.pub` trong image gốc với SHA-256 `207e4696d3c05f7cb05966aee557307151f1f00217af4143c1bcaf33b8df733f`. Verifier chỉ tin khóa lấy từ image, so bản sao 6165ee59.pub trong bundle với khóa đó. URI file trong manifest chỉ ghi nguồn gốc, verifier không mở đường dẫn do manifest cung cấp.
5. Kiểm tra chữ ký cả hai index trước khi đối chiếu gói. Kiểm tra chữ ký từng APK, đọc lại header bằng apk index, so C, tên, version, arch và kích thước. Thử keyring trống với cả hai index và một gói, cùng một payload được sửa và nén lại. Các kiểm tra này lặp lại khi đọc CAS.

## Kết quả khôi phục

[CI 53291106573](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106573) chạy riêng từng họ với quyền contents: read. Mỗi job qua 38 test gồm 9 acquisition, 6 manifest, 13 CAS và 10 test mới. Đã tải hai ZIP, kiểm tra SHA-256 theo GitHub và đối chiếu cả sáu file JSON. Báo cáo acquisition, restore và verify đều trùng từng byte với bản Cloud.

| Họ | Job | Artifact | SHA-256 ZIP |
| --- | --- | --- | --- |
| Python | 165035546992 | [18461889773](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106573/artifacts/18461889773) | `fd7444b88a0fca1e2704e1aa22268c9858f0f3fe12ba2073fc6199e7023c26df` |
| Terraform | 165035546511 | [18463071599](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106573/artifacts/18463071599) | `771c426ea764e6be7e0401b250d64dfc08b0b5fb4dbdd133eb47886d6066bb18` |

Mỗi lần thử tạo một bản sao độc lập với inode của object ban đầu, sau đó dọn toàn bộ CAS chính tạm và thư mục tải. Tiến trình mới khôi phục vào CAS trống từ bản sao, không kéo lại image hoặc tải lại file. Tiến trình thứ ba đọc CAS vừa khôi phục và xác minh lại. Docker chạy non-root, root filesystem chỉ đọc, --pull=never, --network none. Tất cả lần thử chỉ dùng local storage cùng máy. Hai runner độc lập tái tạo được cùng byte từ CDN. Chưa kiểm chứng mất toàn máy hoặc khôi phục từ nơi lưu giữ dài hạn.

| Kiểm thử lỗi trên từng họ | Kết quả bắt buộc đã quan sát |
| --- | --- |
| Thiếu bản sao | Dừng khi mở file, không tải thay thế |
| Sửa một byte trong archive | Từ chối theo digest |
| Đưa archive của họ còn lại | Từ chối do khác kích thước, kiểm tra hoán đổi descriptor riêng cũng bị chặn |
| Giả lập native verifier thất bại sau khi kiểm tra archive | Không để lại CAS đích |
| Làm hỏng bản sao object đã nhập CAS | Lần đọc sau từ chối, không tự sửa và không ảnh hưởng backup |

[CI AL2023 53291106529](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106529) cũng đạt sau khi dùng chung hàm đóng gói. Báo cáo bundle trong artifact 18462478124 trùng từng byte với bản trước 18459253600.

## Hướng dẫn khôi phục cục bộ

Dùng đúng commit đã kiểm tra cùng Docker Linux, Python 3, hai image linux/amd64 đã có sẵn theo digest và bản sao lưu riêng. Thư mục cha do chính người chạy kiểm soát. Không lấy digest phê duyệt từ tệp đi kèm bản sao. Chạy từ gốc repo, thay đường dẫn backup bằng thư mục chứa hai archive riêng tư.

```sh
set -eu
umask 077
backup=/workspace/alpine-recovery/backup
mkdir -p "$PWD/.local-os-packages"
root=$(mktemp -d "$PWD/.local-os-packages/restore.XXXXXXXX")
for family in alpine-python alpine-terraform; do
  python3 scripts/alpine_cas.py restore "$family" --backup "$backup/$family.tar" \
    --store-root "$root" --report "$root/$family-restore.json"
  python3 scripts/alpine_cas.py verify "$family" --store-root "$root" \
    --report "$root/$family-verify.json"
done
```

CAS có dạng `<root>/<family>/objects/sha256/<archive-digest>`. Lệnh restore yêu cầu thư mục của họ chưa tồn tại. Lệnh verify dùng CAS hiện có. Các report được tạo độc quyền. Nếu kiểm tra thất bại, giữ bản cũ để điều tra và thử trên thư mục mới với bản sao đã được xác minh. Không commit thư mục khôi phục.

## Điều kiện ra quyết định

- Đề nghị reviewer kiểm tra riêng mỗi base, digest descriptor, hai index, trust anchor, giao dịch và nghĩa vụ phân phối. Ghi danh tính reviewer, ngày, phạm vi và digest được duyệt trong commit quyết định riêng. Tại thời điểm bàn giao, cả hai hồ sơ đều có `approved_lock=false`.
- Cần xác định nơi lưu giữ được duyệt, hạn giữ, quyền truy cập và diễn tập mất máy. Các report CI chỉ giữ 14 ngày. Chưa có quyền publish package, tag hoặc thay đổi settings. Xem [đề xuất lưu trữ](STEP04-os-package-storage-proposal.md).
- `transaction_replayed=false` và `durable_storage=false`. Chưa chấp nhận tái lập image, chưa kết luận về lỗ hổng của image tương lai và chưa chuyển sang M2.
