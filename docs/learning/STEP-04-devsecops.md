# STEP 04 — DevSecOps (kế hoạch, chưa triển khai/verified)

## 01 Objective
Pipeline reproducible, đánh giá quality/security, policy và real local E2E; có evidence truy xuất được. Chỉ bắt đầu sau Step 03 DONE.

## 02 Fundamentals
- Ruff = lint + format; Pytest = assertion; Bandit = static Python security analysis.
- Gitleaks = secret scanning; Trivy = vulnerability/misconfiguration/secret scanning; SBOM = inventory software components (không tự chứng minh không CVE).
- Terraform plan = resource intent; OPA = policy-as-code, negative fixtures chứng minh vi phạm bị chặn.
- Pin dependencies/actions/digests để tăng reproducibility; vẫn cần cập nhật có kiểm tra.
- CI gate khác branch protection; permissions, required checks cần kiểm chứng và phê duyệt khi ảnh hưởng main.

## 03 Implementation — planned
Workflow trên dev, two service tests/scans, Terraform fmt/init/validate và plan trong runtime cô lập, least privilege/public access OPA positive/negative tests, emulator E2E, artifact SBOM/report không chứa secrets. Không publish state/plan thô.

## 04 Debugging — planned
Nếu gate fail, đọc logs đã khử bí mật, xác định root cause, sửa dependency/config/test đúng phạm vi và rerun. Không disable scanner, giảm severity, ignore vô căn cứ, dùng AWS thật hay bypass TLS.

## 05 Verification — pending
Chưa có kết quả full CI. Step 01/02 isolated CI đã xanh, nhưng không thay full Step 04. Mục tiêu: tất cả gates, negative policy tests và E2E pass; SBOM/report truy xuất được, branch protection kiểm tra theo quyền.

## 06 Lessons learned
Bài tập: giải thích vì sao OPA policy trên plan không chứng minh runtime IAM enforcement? Plan là cấu hình dự kiến, enforcement phụ thuộc dịch vụ thật và identity runtime; emulator không chứng minh đầy đủ.
