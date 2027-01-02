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

## First implementation candidate — 2026-12-27
- Objective: kiểm chứng code, secrets, image supply chain, infrastructure intent, E2E trong một gate.
- Fundamentals: plan có giá trị unknown khi ARN chưa được tạo; cần kiểm tra cấu hình trước apply và policy materialized sau apply, không coi unknown là an toàn.
- Implementation: workflow devsecops.yml; OPA inventory/public access + IAM exact allowlist; Gitleaks full history; Trivy/SBOM; aggregate gate; threat model.
- Debugging/Verification: CI pending, chưa tuyên bố pass. Pin đầy đủ dependencies/base image còn thiếu.
- Lessons: SBOM là inventory, scan là evidence tại thời điểm quét; OPA không chứng minh IAM runtime enforcement.

## Run 52053476300 — Rego parse errors
- Objective: OPA must load and run all policy tests before provisioning.
- Fundamentals: Rego expresses OR via multiple rules with the same head; `with` modifies an expression, not an argument within `count()`.
- Implementation: incremental `is_iam_reference` rules and intermediate `violations` binding in tests.
- Debugging: parse errors at terraform.rego:67 and terraform_test.rego:14; no actual policy verdict was reached.
- Verification: quality and Gitleaks passed; OPA failed, downstream checks skipped; regression run 52053476166 passed. Fix pending CI.
- Lessons: syntax failure is not evidence of denied infrastructure; keep fail-closed behavior and rerun all checks.

## Run 52055653770 — Plan state lock
- Objective: run policy checks against the actual saved plan before applying it.
- Fundamentals: plan and apply must use the same backend/state; lock prevents concurrent changes. A bind mount can be writable even when the image workdir is not.
- Implementation: explicitly pass -state=/runtime/terraform.tfstate to plan, matching apply.
- Debugging: OPA 6/6 PASS, Terraform validate PASS; plan failed opening default terraform.tfstate with permission denied.
- Verification: E2E/scans/SBOM skipped; new CI required. No chmod 777, root execution or -lock=false.
- Lessons: trace where a tool stores state, not only where its output file is written. A plan file and a state file are different artifacts.

## Run 52061418052 — Docker image identity
- Objective: scan the actual image used in E2E, not an unrelated tag.
- Fundamentals: image IDs are content-addressed sha256 identifiers, tags are mutable names. Docker Compose can print an unprefixed 64-digit ID.
- Implementation: inspect active container .Image, resolve tool image tag to .Id, validate canonical sha256 ID, save image by ID and record ID alongside SBOM/scan.
- Debugging: Docker rejected the raw hex ID before Trivy started. This is a tooling failure, not a vulnerability finding.
- Verification: OPA 6/6, plan/apply 9 resources, TLS and E2E 7/7 (37.42s) PASS; scan failed, downstream checks skipped. Regression run 52061418133 PASS. Fix pending CI.
- Lessons: trace the immutable identity of the artifact tested and scanned. Never equate scanner startup failure with zero CVEs.

## Run 52067086090 — Supply chain security
- OPA 6/6, Terraform 9 resources, TLS and E2E 7/7 passed; Trivy exited 1 on Terraform image and uploaded partial evidence. Upgrade Terraform and Alpine first, retain provider compatibility pin for isolated comparison; provider remediation remains required. Collect all vulnerability scan reports without waiving failure; share DB cache, run filesystem scan independently. Do not infer zero CVEs from successful application tests. New CI required.

## Run 52072141887 — Non-root tool images
- Objective: enforce least privilege by default, not only by Compose overrides.
- Fundamentals: Dockerfile USER controls default runtime uid; build-time package installation can remain root. Host UID override is necessary for private bind mounts.
- Implementation: USER 10001:10001 for Terraform and integration/bootstrap, update integration OS packages; verify image metadata and actual UID with --network none.
- Debugging: Trivy DS-0002 HIGH found missing USER even though several commands already override uid. Do not use chmod 777 or suppress the finding.
- Verification: prior regression PASS; image/FS gates FAIL, new candidate pending. SQS/S3 encryption and provider vulnerabilities still open.
- Lessons: test the default image configuration independently from the deployment configuration.

## Run 52074993150 — SQS encryption configuration
- Objective: address AWS-0096 on both queues.
- Fundamentals: SSE-SQS uses SQS-managed encryption; no customer KMS key or new runtime IAM permission is required. Emulator metadata is not physical encryption proof.
- Implementation: explicit Terraform attributes, fail-closed OPA rule and three focused tests, two parametrized HTTPS integration checks.
- Debugging: non-root remediation verified; image/FS gates still fail. Do not suppress findings or change IAM to make a scan pass.
- Verification: previous run non-root, OPA 6/6, apply 9 resources and E2E 7/7 pass. New candidate pending CI.
- Lessons: distinguish configured control, API-visible behavior, and real security enforcement.

## Run 52078062071 — Packaging-tool attack surface
- Objective: eliminate unnecessary packaging tooling and its vendored dependencies in integration/bootstrap runtime.
- Fundamentals: multi-stage build separates install-time tools from runtime dependencies; pip may vendor its own libraries independently of the installed application versions.
- Implementation: build venv with existing requirements, pip check, uninstall setuptools/pip in venv and base runtime, remove ensurepip, copy only venv and tests, retain numeric non-root.
- Debugging: downloaded artifact confirms five HIGH findings per tool image in msgpack/setuptools/urllib3; no findings suppressed. Actual package origin and final remediation pending rescan.
- Verification: previous OPA 9/9, E2E 9/9, SQS AWS-0096 gone, regression PASS; full security gate still FAIL. New candidate pending.
- Lessons: scanner reports can include vendored dependencies and bundled wheels; upgrade or remove only unused tooling and verify the resulting image.

## Run 52084552429 — Recovery controls
- Objective: address AWS-0090 and AWS-0024 without widening runtime IAM.
- Fundamentals: S3 object versioning and DynamoDB PITR are distinct recovery controls; emulator configuration metadata is not durability proof.
- Implementation: explicit Terraform settings, exact ten-resource OPA inventory, deny rules, three focused policy tests and two API checks.
- Debugging: previous packaging remediation left only Terraform HIGH/CRITICAL findings according to automation artifact analysis; FS remains failing.
- Verification: previous regression PASS, OPA 9/9, E2E 9/9; candidate pending. No claim actual restore works.
- Lessons: validate local API compatibility before treating cloud security controls as implemented.

## Run 52086100826 — Health checks and independent evidence
- Objective: remove missing HEALTHCHECK findings and retain persistence evidence when scans fail.
- Fundamentals: liveness is distinct from readiness and business correctness; one-shot tools need capability checks rather than daemon probes.
- Implementation: five Dockerfile probes, CI service health polling and isolated tool checks, persistence conditional on E2E success and no cancellation.
- Debugging: previous OPA 12/12, E2E 11/11, 10 resources PASS; image/FS FAIL skipped persistence. Keep scanner exit codes and aggregate gate unchanged.
- Verification: candidate pending; worker TLS probe does not establish successful polling; emulator listener does not prove authenticated API; no physical durability claim.
- Lessons: collect independent evidence without masking security failures.

## Run 52091453338 — Pre-apply IAM verification
- Objective: close the known gap where computed ARNs deferred full IAM verification until after apply.
- Fundamentals: deterministic local account/region and resource names make policy JSON known in a first-create plan; unknown permissions should fail closed.
- Implementation: known ARN expressions, exact plan policy/user checks, retain materialized state checks, four tests for correct, unknown, wrong user and wildcard policy.
- Debugging: health checks and independent persistence passed, DS-0026 gone; scan gates still failed. No suppression of direct user findings.
- Verification: previous OPA 12/12 and E2E 11/11; candidate pending CI. IAM enforcement on real AWS not proven.
- Lessons: validate least privilege before provisioning as well as after provisioning.

## 27/12/2026 — P0 capability evidence

Run [52122885079](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52122885079), source `90716f6`: STS identity, KMS ListKeys, S3 GetBucketLogging responded; S3 Control failed at endpoint connection. OPA 18/18 and E2E 11/11 passed, both security scans failed. A successful list API does not establish encryption or IAM enforcement. Next candidate tests CreateKey, Encrypt and Decrypt in disposable local CI, without changing runtime permissions or storing sensitive output. Result pending. Keep all gates and existing architecture.

## KMS verification — run 52140710342
- Source 493b17bd266e52f01dfa4b71ea52bf110749f68e; regression 52140710322 PASS. OPA 18/18, Terraform 14, E2E 11/11 (37.44s), TLS/isolation/persistence PASS; image and FS gates FAIL, five infrastructure findings unchanged. KMS CreateKey and Encrypt api_success, Decrypt roundtrip_verified on emulator 1.0.1400. S3 Control still EndpointConnectionError.
- Candidate: separate disposable bucket and key, block public access, configure default SSE-KMS with bucket key disabled, read back configuration, put object without explicit encryption header, verify HeadObject encryption/key metadata and GetObject round trip. No change to evidence bucket, Terraform inventory or service IAM. API errors recorded as compatibility evidence, not acceptance; mismatches fail. No physical encryption or IAM enforcement claim. CI pending. Supply chain blocker remains open.

## SSE-KMS verification — run 52142995709
- Source b0b74a9; regression 52142995748 PASS. OPA 18/18, 14 resources, E2E 11/11 (37.49s); both Trivy gates FAIL, five infrastructure findings unchanged. All eight disposable SSE-KMS operations successful, including configuration, metadata and object round-trip. No physical encryption or IAM enforcement claim.
- Candidate: Terraform dedicated rotating KMS key and S3 default SSE-KMS (bucket key disabled); worker only GenerateDataKey/Decrypt on exact key ARN with ViaService and object-prefix encryption context. API unchanged. Account-root key policy delegates to IAM, not runtime wildcard permission. To avoid unknown key ARN in pre-apply IAM, isolated OPA-guarded key-only plan first, then full 16-resource plan requiring key no-op and known ARN; post-apply state checks. New Rego negative tests and E2E metadata check. Candidate CI pending; no finding claimed fixed. Terraform/provider CVEs remain open.

## Evidence SSE-KMS verification — run 52200787713
- Source 1bddb9acb4ca32dcbefab1e588177019110af66b; regression 52200787646 PASS. OPA 24/24; key-only apply 1, full apply 15 (16 total); E2E 11/11 (37.61s, one warning), TLS, health, isolation and persistence passed. AWS-0132 no longer reported; remaining AWS-0025, AWS-0089, AWS-0123 twice. Both Trivy gates remain FAIL; artifact 18012237107. No production IAM enforcement or physical encryption claim.
- Candidate: separate disposable DynamoDB table with distinct KMS key, explicit SSESpecification, DescribeTable ARN/status verification, PutItem/GetItem round-trip. No change to index table, runtime permissions or Terraform inventory. API errors are discovery evidence; metadata or data mismatch fails. No new gate waiver. CI pending; supply chain and STS blockers remain open.

## DynamoDB KMS verification — run 52217881190
- Source a14a9f8; STEP 03 regression 52217881175 PASS. OPA 24/24, 16 resources, E2E 11/11 (37.67s); disposable DynamoDB CreateKey/CreateTable/DescribeTable/PutItem/GetItem all successful. Four FS findings remain; both security gates still open. No syntax error found in reviewed local log.
- Candidate: dedicated rotating index key, explicit DynamoDB SSE and preserved PITR; guarded key-only phase now creates exactly two keys, full 17-resource inventory retains both unchanged. OPA validates distinct local key ARNs and index encryption before/after apply; runtime IAM unchanged (no direct index KMS permissions). Added negative tests and API metadata E2E. Service grant enforcement and real recovery remain unproven; CI pending. No finding claimed resolved.

## DynamoDB KMS regression — runs 52220113356 / 52220113343
- Candidate fec011d: OPA 29/29 and 17 resources apply PASS; E2E test_e2e and test_pending_recovery timed out waiting for COMPLETED, both workflows FAIL. AWS-0025 absent from candidate scan, but change not accepted. Root cause not established; do not infer KMS permission denial from timeout. Restore six Terraform/policy/test files from verified a14a9f8, retaining S3 SSE-KMS. AWS-0025 expected to return; no suppression. Add worker-credential conditional PutItem/UpdateItem/GetItem baseline diagnostic after E2E in disposable CI; no policy expansion, no credentials or payload output. This baseline test does not prove encrypted runtime access. CI pending. Next: isolate encrypted-table worker operations and service grant semantics before retrying encryption.

## Index baseline restoration — runs 52221741773 / 52221741798
- Source 2e2d320: regression PASS, OPA 24/24, 16 resources, E2E 11/11 (37.68s), Worker conditional PutItem/UpdateItem/GetItem roundtrip PASS. Both scan gates FAIL; AWS-0025 returned as expected alongside AWS-0089 and two AWS-0123. Artifact 18019588893. Root cause of encrypted-index regression remains unproven.
- Candidate: disposable CI-only A/B test after baseline E2E and scans, stops both apps, compares exact Worker reserve/read/complete/read operations under provisioner and Worker credentials on the same index before and after UpdateTable SSE-KMS; key policy matches rejected candidate. Verify metadata, capture sanitized per-stage results and grant count only. No runtime permission changes, no Terraform changes, no persistent local mutation; restart destroys disposable state. UpdateTable path differs from CreateTable; report inability to reproduce rather than infer success. Candidate CI pending. No access logging work until regression understood. AWS reference: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/encryption.usagenotes.html

## Encrypted index A/B diagnosis — run 52223528101
- Source baeeef9; regression 52223528107 PASS; OPA 24/24, 16 resources, E2E 11/11 (37.68s). Both scans FAIL; four FS findings unchanged. Artifact 18020548988. A/B output: all provisioner/worker baseline operations verified; encryption metadata and grant listing verified (1 grant); all encrypted provisioner operations verified; encrypted.worker.reserve returned AccessDeniedException. Worker key permissions are the leading causal hypothesis, not yet confirmed at individual action level.
- Candidate: restore dedicated index CMK/Terraform/PITR and exact 17-resource two-phase OPA plan from fec011d; add separate Worker GenerateDataKey/Decrypt statement on index ARN, constrained to DynamoDB us-east-1 and exact table/account encryption context. No grant creation/admin or API permissions. Require both S3 and DynamoDB KMS scopes independently in pre/post-apply OPA; seven targeted negative tests. Replace destructive A/B workflow step with runtime diagnostic against Terraform-created encrypted index, executed even when E2E or scans fail provided provisioning succeeded. Historical A/B script retained. Full E2E and scans remain required. Candidate CI pending; root cause fix and AWS-0025 resolution not yet verified. If emulator cannot satisfy scoped conditions, do not broaden policy or waive gates. AWS references: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/encryption.usagenotes.html and https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/BulkPutItems.Considerations.html

## Supply-chain evidence and isolated remediation — 28/12/2026
- Verified current artifact 18026565043 by extracting its ZIP and all six Trivy image JSON reports. Terraform Core 5 HIGH; AWS provider 55 HIGH/2 CRITICAL; other five images zero HIGH/CRITICAL in this scan. 62 findings, 53 distinct advisory IDs. Core stdlib 4, x/net 1; provider stdlib 30, x/crypto 10, x/net 8, grpc 4, x/mod 2, x/text 2, otel 1. Critical CVE-2026-33186 and CVE-2025-68121. Earlier artifact-specific dependency assertions should not be treated as independently verified; this current artifact was actually extracted.
- Runtime source 8fa3f13, CI 52233987425: OPA 36/36, 17 resources (2+15), E2E 12/12, 37.55s; all eight encrypted-index diagnostic operations verified, regression 52233987469 PASS. AWS-0132 and AWS-0025 absent; remaining AWS-0089 and two AWS-0123. Full MVP gates still FAIL. Emulator authorization and physical encryption are not production evidence.
- Upstream GitHub release checks: Core latest v1.17.3 (Go 1.26.11), provider latest v6.75.0; emulator issue #56 still open. Source candidate builds independently on immutable verified Core 1.17.3 ae1d170d0a48b0b5f70666c43d6d190c9ca49b55 and provider 6.22.0 4ffb84dcf85055333c1875a998300659d760730c with Go 1.27.5 and upgraded modules; x/net v0.64.0 itself requires x/crypto v0.60.0 and x/text v0.44.0; grpc v1.83.2 requires otel v1.44.0. Candidate CI only, no change to default image or runtime policies. Module resolution/build may fail; verify actual build-info, checksums, scan, TLS, OPA, E2E. Local filesystem mirror creates a candidate-specific provider lock; do not distribute as an official upstream binary. Existing gate unchanged; individual candidates retain other binary's findings and should not pass full image gate until combined validated. No security waiver.

## Source remediation results — run 52235968170
- Candidate source b867abd. Core job 161534212733 built Go 1.27.5, passed OPA 36/36, Terraform apply 2+15 resources, E2E 12/12 (37.50s), TLS and encrypted-index runtime diagnostic. Artifact 18026331958 extracted and compared against 18026565043 using (target, package, advisory): 5 original Core findings no longer reported; 57 unchanged provider findings (55 HIGH, 2 CRITICAL); 1 newly reported Core HIGH CVE-2019-19316 for github.com/hashicorp/terraform pseudo-version v0.0.0-20261202125323-ae1d170d0a48+dirty. Total 62 -> 58 (56 HIGH, 2 CRITICAL). HashiCorp advisory says fixed in 0.12.17; candidate source is 1.17.3, likely scanner version attribution issue, not yet accepted; preserve raw finding, no ignore or metadata spoof. https://github.com/hashicorp/terraform/security/advisories/GHSA-4rvg-555h-r626
- Provider job 161534212389 failed before compile: x/net 0.64.0, x/crypto 0.60.0 and x/text 0.44.0 require x/mod 0.42.0 instead of explicitly requested 0.40.0. No provider candidate scan; no claim of remediation. Change only x/mod pin to 0.42.0 (confirmed upstream tag); capture initial commit and Go version even on failure. Repeat independent candidate CI. Baseline/default image unchanged, strict gates unchanged, no promotion. STEP 03 run 52235967997 PASS.

## Source remediation packaging and version attribution — run 52237407006
- Source 0e3eb84: both builds and module resolution PASS; Core job 161538805376 OPA 36/36, 17 resources, E2E 12/12 (37.65s); provider job 161538804962 same OPA/apply, E2E 12/12 (37.71s), both encrypted runtime diagnostics passed. STEP 03 52237407057 PASS. Artifact IDs 18027077578 and 18028645129; scan evidence read from job JSON output. Core image: 1 historical Core HIGH CVE-2019-19316 plus 57 unchanged provider findings. Provider image: 5 unchanged Core HIGH, 57 old provider findings at .terraform/providers, plus 1 CRITICAL CVE-2018-9057 at candidate-mirror. New provider dependency findings absent on candidate binary but runtime identity was not proven; previous compatibility result is provisional because stock provider remained in image.
- Core advisory https://github.com/hashicorp/terraform/security/advisories/GHSA-4rvg-555h-r626 fixed 0.12.17, fix 6db3cf8e5b4cfb2a3cd1d99a813b50b2d5d363bb is ancestor of pinned 1.17.3. Provider CVE https://www.cve.org/CVERecord?id=CVE-2018-9057 affects through v1.12.0; pinned v6.22.0 source internal/service/iam/user_login_profile.go uses crypto/rand.Int(rand.Reader, charsetSize), not vulnerable PRNG. Both observations support version-attribution false positive assessment, not scan acceptance. Exact release refs verified by GitHub API. Go 1.27.5 source cmd/go/internal/load/pkg.go stamps VCS-derived version and dirty state; provider's unversioned module path with go.mod means v6 tag may not satisfy semantic import version rules (modfetch/coderepo.go). Do not falsify module path/version or hide dirty state.
- Candidate fix: fetch exact upstream release tag and verify pinned commit, preserve true VCS metadata; generate provider Dockerfile without original init layer, initialize directly from mirror, verify one physical provider binary and exact SHA-256 of executable before and after provisioning, retain generated Dockerfile and runtime hash evidence. Keep Trivy raw HIGH/CRITICAL gate and full JSON. No VEX filter or ignore; historical findings may remain until scanner attribution is corrected or an explicitly reviewed policy decision is made. Default image unchanged. CI pending.

## Candidate identity verification — run 52250616801
- Source 5c9789b; both independent builds, tag verification, OPA 36/36, 17 resources, E2E 12/12, TLS and encrypted index runtime PASS; STEP 03 52250616692 PASS. Core SHA-256 c9ac1992f0753f69b95b1f0e8c80ee952fe788073a31e9e276f1d46a74ff8729 matches built image executable; Provider SHA-256 f82791baeaf3bf75841f33eb6fcd08494a3e0363e1d11258552aef2b5bf379f5 matches initialized executable; old provider absent. Core artifact 18032770395, provider 18032451852; job log JSON confirms Core v1.17.3+dirty now has zero HIGH/CRITICAL, provider rebuild has zero original dependency findings but CVE-2018-9057 remains on pseudo-version. Independent image scans still red due to unchanged counterpart (Core candidate 57 findings; provider candidate 5+1).
- Attribution cause: pinned Trivy v0.69.3 pkg/dependency/parser/golang/binary/parse.go chooses ldflags version for pseudo-version, but isVersionXKey only accepts .version or .ver, not upstream .ProviderVersion. Go 1.27.5 cmd/go/internal/load/pkg.go omits -ldflags in build info when -trimpath is enabled. Candidate introduces conventional version.Version symbol initialized to dev with ProviderVersion alias; linker sets the same real base release 6.22.0 as previous build. No module path or pseudo-version rewriting, preserve dirty VCS and source patch; provider-only omission of trimpath retains linker flags and may expose non-secret CI build paths/reduce cross-path reproducibility. Unit test validates actual provider version, build-info asserts flag and dirty status, scanner inventory must explicitly identify main module as 6.22.0, no missing-package acceptance. Raw Trivy HIGH/CRITICAL exit remains unchanged. Core path unchanged. Candidate CI pending; no combined image or promotion yet. References: https://github.com/aquasecurity/trivy/blob/v0.69.3/pkg/dependency/parser/golang/binary/parse.go and https://github.com/golang/go/blob/go1.27.5/src/cmd/go/internal/load/pkg.go

## Combined patched Terraform image candidate — 28/12/2026
- Independent CI 52256196808 on f94e716 completed: Core job 161598758150 and Provider job 161598757868 both built, SHA-256 verified, OPA 36/36, apply 17 resources, E2E 12/12 (37.66s/37.48s), encrypted index runtime PASS. Core SHA c9ac1992f0753f69b95b1f0e8c80ee952fe788073a31e9e276f1d46a74ff8729; Provider SHA 9b783eb750bc43817050e01b9ab5de4a5eea65c06e7eb1053636c10165311970. Core artifact 18034337692, Provider 18033099791. Trivy job JSON: zero HIGH/CRITICAL on each rebuilt binary, Provider main module attribution verified 6.22.0. Historical CVE-2019-19316 and CVE-2018-9057 absent; independent image gates remain red only for stock counterpart (57 and 5 findings respectively). STEP 03 52256196866 PASS. All 62 original findings absent on respective rebuilt binaries, not yet verified together.
- Combined candidate now selected in full DevSecOps MVP local job via COMPOSE_FILE override. Rebuild from pinned upstream tags/commits with existing verified script, Go 1.27.5, module checksum verification, source patches and build metadata retained. Dockerfile.combined copies both binaries before init, uses local provider mirror and network-disabled init, verifies hashes and one physical provider; non-root and TLS/OPA/least privilege unchanged. Full six-image Trivy/SBOM and FS gates retained; added package inventory checks for both binary main modules, Go version and x/net, no suppression. All quality/secrets, health, E2E, persistence and aggregate gates retained. Longer local job timeout 100 min for two builds. Default local Dockerfile and STEP 03 baseline remain unchanged until combined candidate verified per ADR-002; no promotion or claim of full image clean yet. Known FS blockers AWS-0089 and two AWS-0123 remain. Source module lock snapshots and provenance uploaded; independent build paths may vary Provider hash. No architecture change, AWS real or main merge. CI pending.

## Combined Terraform acceptance and S3 access logging probe — run 52261345460
- Source 6930861; STEP 03 52261345478 PASS. MVP local job 161615712241: rebuild and identity checks PASS, Core SHA c9ac1992f0753f69b95b1f0e8c80ee952fe788073a31e9e276f1d46a74ff8729, Provider SHA 268624e475b138ce81b8af057d6dff68d6410814287cc2e33260f09fffc4ea1f; OPA 36/36, 17 resources, E2E 12/12 (37.49s), TLS, isolation, health, persistence, encrypted-index runtime all PASS. All six image scan/SBOM checks PASS, both rebuilt main modules identified with zero HIGH/CRITICAL. 62 initial image findings absent in combined candidate, no suppression. Artifact 18038690419. Quality and secrets PASS. FS gate and aggregate FAIL only for existing AWS-0089 LOW and two AWS-0123 MEDIUM. Combined CI toolchain verified; local default baseline remains separate until an explicit reproducible promotion, no architecture change.
- Next isolated candidate: S3 access logging probe on two random disposable buckets in CI only, no mutation of sentinel-evidence. Source SSE-KMS, target SSE-S3, four public access block flags on both; destination policy only logging.s3.amazonaws.com s3:PutObject exact prefix, aws:SourceArn and aws:SourceAccount; read back policy/logging/encryption, ensure target has no logging, perform source roundtrip, observe actual matching log record and AES256 metadata within 30-second polling window. No synthetic logs written to target; no payload or log content emitted. API errors recorded as diagnostic outcomes, not acceptance; metadata mismatches fail. No log observed in bounded window is inconclusive (AWS best-effort delivery). Terraform/OPA unchanged until probe results; no finding claimed fixed. Existing security gates unchanged, CI pending. AWS reference: https://docs.aws.amazon.com/AmazonS3/latest/userguide/enable-server-access-logging.html and https://docs.aws.amazon.com/AmazonS3/latest/userguide/ServerLogs.html

## S3 access logging Terraform candidate — 28/12/2026
- Verified CI 52266322101 (cd054e3), local job 161632145584: OPA 36/36, E2E 12/12 (37.63s), six image scan PASS, both rebuilt binaries 0 HIGH/CRITICAL; regression 52266322218 PASS. Artifact 18039342389. Disposable logging probe verified configuration, policy, SSE-KMS source, SSE-S3 target, no recursion and roundtrip. Delivery not_observed_within_30s; inconclusive. FS still AWS-0089 + AWS-0123 twice.
- Candidate adds six Terraform resources (23 total): dedicated sentinel-access-logs bucket, four public block flags, SSE-S3, versioning, exact log delivery bucket policy and evidence logging. No runtime IAM changes. OPA validates exact plan/state configuration and rejects wrong target, recursion, public access, grants, prefix, encryption, versioning and broad policy. State extraction limited to selected fields. Runtime readback is a separate mandatory check; disposable actual delivery diagnostic remains separate and does not claim delivery. Existing gates unchanged. Scanner may flag the deliberately non-logging destination for AWS-0089 or SSE-S3 for AWS-0132; do not enable recursive logging or suppress finding. CI pending, no claim of clearance until verified.

## S3 logging OPA syntax correction — 28/12/2026
- CI 52278151992 on c3ea8e14: local job 161671463683 failed loading policy at terraform.rego:345: rego_parse_error: unexpected default keyword. Combined source rebuild, quality, secrets and STEP 03 52278151834 PASS; MVP apply/E2E/image scan skipped. FS scan reports only two AWS-0123 MEDIUM, AWS-0089 absent; not yet logging acceptance. Artifact 18043107772.
- Fix reserved Rego identifier default -> encryption_default in valid_logging; predicates, exact logging policy, tests and gates unchanged. Re-run full CI after fix. Runtime configuration and actual delivery remain separate; no claim of delivery or new combined-image scan until evidence. Automation was observed disabled before this manual turn; left unchanged.

## S3 logging negative-test fixture and fail-closed correction — 28/12/2026
- CI 52294417670 (db84e48), local job 161725620247: Rego parse fixed, OPA 50/51; test_logging_missing_denied failed. Trace shows valid_logging(bad) correctly rejects missing resource, but object.union recursively merges nested objects and restores the removed key when constructing the post-apply test input. FS scan still only two AWS-0123 MEDIUM, no AWS-0089; apply/E2E/image scan skipped. Quality/secrets PASS.
- Replace all eight logging state test inputs with explicit JSON Patch replacement of /logging, preserving negative assertions. Guard state lookup with object.get(input, "logging", {}) and require object type, so entirely missing/null logging is denied rather than undefined; add tests for missing field, null and missing plan resource (54 tests expected). Move existing OPA gate before expensive combined Go source rebuild to fail fast; no removal of any gate or runtime permission change. CI pending; no claim of 23 applied resources or new E2E/log delivery. Automation still disabled; unchanged.

## S3 logging known-plan bucket references — 28/12/2026
- CI 52298952563 on 1f6a564, local job 161740714084: OPA 54/54, quality/secrets and combined source rebuild PASS. Isolated KMS apply 2 resources PASS; full plan 21 creates, OPA gate exit 1 before apply. Plan log shows bucket and target_bucket unknown for logging, policy, public block, encryption and versioning because .id is computed; strict logging predicate expects known names. E2E, image scan and runtime logging skipped. FS reports only AWS-0123 twice, AWS-0089 absent. Artifact 18053226498.
- Replace six logging bucket references from computed .id to explicit .bucket attributes; preserve dependency graph, exact names, all existing OPA conditions and state checks. Add safe reason-code output on policy failure (only static deny messages, no raw plan/state) with existing fail-defined gate retained. CI pending; 23 planned, only 2 applied in prior run, no runtime acceptance. Automation remains disabled, unchanged.

## S3 access logging configuration acceptance — CI 52310811160
- Verified 951f323, local job 161780652796: OPA 54/54; pre/post apply PASS; 2 + 21 = 23 resources created; E2E 12/12 (37.56s), TLS, isolation, health, persistence, encrypted index runtime 8/8, quality/secrets and all six image scans/SBOM PASS. STEP 03 52310811098 PASS. Artifact 18057483240. FS and aggregate FAIL only for two AWS-0123 MEDIUM; AWS-0089 absent. No regression requiring correction in logging configuration.
- Runtime terraform_s3_logging_configuration verified all six checks (BlockPublicAccess, GetBucketLogging, GetBucketPolicy, NoRecursiveLogging, TargetSSES3, TargetVersioning). Separate disposable delivery experiment still not_observed_within_30s; configuration verified, delivery inconclusive, no fabricated logs, no claim of unsupported service. No AWS real or suppression. Keep STEP 04 open for P1 STS/roles/session refresh, delivery and recovery/replay; no new implementation in this acceptance-only turn. Automation observed disabled again, unchanged.

## P1 disposable STS role compatibility candidate — 29/12/2026
- Baseline executable 951f323, CI 52310811160 verified OPA 54/54, 23 resources, E2E 12/12, logging configuration 6/6, six image scans 0 HIGH/CRITICAL. HEAD 96568ce documentation only; AWS-0123 x2 remain. Automation observed disabled; unchanged.
- Add isolated CI-only probe_sts_roles.py: two random issuer users and two roles, exact trust and assume-only policy readback; explicit local HTTPS/CA/account; temporary credentials, exact assumed-role identity, absent/wrong token and cross-role negative checks, fresh AssumeRole from scoped issuer, botocore automatic refresh using short local cache expiry and forced refresh failure. No provisioner passed to scoped clients, no secrets emitted, disposable emulator cleanup. SDK refresh test does not prove server-side expiration; 900s requested duration, actual expiration checked only if returned remaining lifetime <=30s, otherwise explicitly untested. API errors/negative unexpected successes are diagnostic blockers, not acceptance. No application credential provider, runtime IAM, Terraform inventory or OPA changes yet; no AWS-0123 suppression. CI pending. Next evaluate actual results before role migration; secure long-lived issuer lifecycle after bootstrap remains open. No claim of production IAM enforcement.

## P1 STS compatibility verification and real expiration candidate — 29/12/2026
- CI 52344024682 on 665d2da, local job 161894374985: STS diagnostic 16/17 outcomes as expected; both roles assume, exact identity, missing/wrong tokens InvalidClientTokenId, cross-role AccessDenied, both reissue, API SDK refresh/failure PASS; real expiry untested (898 seconds remaining). OPA 54/54, 23 resources, E2E 12/12 (37.59s), six image scans 0 HIGH/CRITICAL, logging configuration/KMS/health/persistence PASS, STEP 03 52344024740 PASS. Artifact 18073021411. FS and aggregate FAIL only two AWS-0123. Automation observed disabled, unchanged.
- Extend same disposable probe: exact per-role permissions on a random encrypted SQS queue, verify policy readback, API send/worker receive-delete and wrong-action negative tests. Both roles SDK refresh/fail-closed; wait for unmodified actual expiration of both original 900s tokens (bounded 960s), test rejection and fresh reissue afterward. No host time manipulation or fake token expiry, no credentials emitted. Existing CI timeout 100m unchanged; adds up to 16m to local job. Probe remains diagnostic; role migration and production IAM enforcement not claimed; secure issuer lifecycle after bootstrap and full S3/DDB/KMS role compatibility remain open. No application/infra/OPA or gate changes; no AWS-0123 suppression. CI pending.

## P1 STS expiry acceptance and Worker storage role candidate — 29/12/2026
- CI 52422237466 on ff22f11, local job 162160772267: all 27 STS outcomes expected; both original sessions rejected after real expiry (SignatureDoesNotMatch, not ExpiredToken), both post-expiry reissue and SDK refresh/failure PASS; SQS role roundtrip PASS and wrong action AccessDenied. OPA 54/54, 23 resources, E2E 12/12 (37.49s), six image scans 0 HIGH/CRITICAL, logging configuration and KMS runtime PASS; STEP 03 52422237497 PASS. Artifact 18104912684. FS and aggregate FAIL only AWS-0123 twice. Automation disabled, unchanged.
- Add disposable Worker role KMS probe with two random buckets, two random encrypted tables, three distinct CMKs and exact account-delegation key policies, issuer trust and assume-only policy, scoped Worker role policy matching ADR-002 S3 prefix and DynamoDB table/account conditions. Explicit TLS endpoint/CA, temporary credentials only for Worker calls. Positive S3 put/head/get with exact SSE-KMS metadata and payload; DDB conditional reserve/read/complete/read. Negative out-of-prefix, wrong bucket/table, deletion, direct KMS calls despite matching contexts (missing ViaService), unrelated key and KMS admin. Only authorization-specific error codes accepted as negative evidence; unexpected success/errors/not_run are diagnostic blockers, not acceptance. Provisioner seeds separate controls and valid ciphertexts, no production resource changes or raw credentials/payloads emitted. Existing CI gates, Terraform inventory, runtime roles and app unchanged; AWS-0123 still open. CI pending; secure issuer lifecycle after bootstrap remains open.

## CI 52438144770 — KMS admin authorization diagnostic
- Objective: distinguish unauthorized API success from actual key-state mutation.
- Fundamentals: implicit deny, explicit session deny and key state are separate checks; HTTP success alone does not establish a state change.
- Implementation: preserve DisableKey negative probe on unrelated disposable CMK; provisioner positive control, before/after DescribeKey, restoration and independent explicit-deny STS session.
- Debugging: previous Worker probe 24/25 expected; only DenyKMSAdmin unexpected_success. No root cause claimed without new evidence.
- Verification: previous OPA 54/54, 23 resources, E2E 12/12, six image scans PASS; FS AWS-0123 twice. Candidate CI pending.
- Lessons: verify both authorization response and side effect; do not migrate roles or weaken gates while unresolved.

## 31/12/2026 — Khi Deny không bảo vệ được khóa thử nghiệm
- Objective — Xác minh Worker có thể thay đổi trạng thái khóa ngoài phạm vi hay không.
- Fundamentals — Kiểm tra riêng danh tính, policy đã lưu, phản hồi API và tác động quan sát được.
- Implementation — Provisioner thử tắt và bật lại khóa. Sau hai phiên cũ, thêm Deny trực tiếp trên role cho DisableKey và GetObject trên đúng object vừa đọc. Đọc lại policy và dùng phiên mới.
- Debugging — CI 52926301462 trên 7fa2558 ghi nhận cả phiên thường và phiên có session Deny đều chuyển Enabled → Disabled. Nếu S3 từ chối nhưng KMS vẫn đổi trạng thái, điều tra riêng đường kiểm tra quyền KMS. Nếu cả hai thành công, kiểm tra áp dụng policy của role trước.
- Verification — Xem worker-role-kms.json trong artifact 18316740086 cho hai phiên đầu. Đối chứng thứ ba chờ CI. Gate mới yêu cầu đủ 36 mục sau các bước quét.
- Lessons learned — Khôi phục khóa giúp cô lập ca thử. Nó không xóa lỗi phân quyền đã xảy ra. Giữ chặn migration.

## 31/12/2026 — KMS authorization negative tests — run 52935285484

### 01 Objective
Xác minh quyền quản trị khóa không thuộc Worker role; giữ nguyên gate khi kiểm thử thất bại.

### 02 Fundamentals
Implicit deny là không có Allow phù hợp. Explicit deny là điều khoản từ chối rõ ràng. Policy readback chỉ chứng minh cấu hình tồn tại; kiểm tra trạng thái tài nguyên trước/sau mới phân biệt API no-op với mutation thật. Emulator không chứng minh IAM enforcement AWS.

### 03 Implementation
Không sửa runtime trong lượt này. Đọc kết quả probe và late evidence gate từ [SHA 44e1617](https://github.com/SteveKO00/sentinel-aws-local/commit/44e16179dacaff15128a8a2d2197295d3c03eab6); lưu nhật ký STATE/TASKS/learning. Giữ nguyên 36 yêu cầu kiểm chứng.

### 04 Debugging
Ba ca DisableKey đều unexpected_success và Enabled -> Disabled. S3 GetObject với role Deny bị từ chối, control provisioner thành công, role identity/policy readback đạt. Bằng chứng nghiêng về giới hạn xử lý quyền KMS của emulator; nguyên nhân bên trong chưa xác minh. Không thêm Deny lặp lại để làm xanh CI, không bỏ gate.

### 05 Verification
[CI 52935285484](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52935285484), [regression 52935285546](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52935285546). OPA 54/54; Terraform 23; E2E 12/12; sáu image scans/SBOM PASS; FS FAIL AWS-0123 x2; authorization 30/36 expected, gate FAIL. Log đã đọc, artifact 18319022507 chưa giải nén. Chưa nghiệm thu role, log delivery hay MVP.

### 06 Lessons learned
Hỏi: Policy có Explicit Deny và readback đúng, có thể kết luận API bị chặn không? Đáp: Không; phải kiểm tra response và hậu quả thực tế. S3 control PASS không chứng minh KMS admin authorization. [AWS security limitations](https://docs.aws.amazon.com/emulator/latest/userguide/security.html). Tiếp tục P2 recovery/replay độc lập, giữ P1 blocked. Đồng bộ Notion pending readback.

## 31/12/2026 — Phục hồi Worker sau gián đoạn khóa evidence
- Objective — Bảo toàn bản tin khi không ghi được evidence.
- Fundamentals — Bản tin trong DLQ chứng minh đường redrive. Chỉ kiểm tra PENDING chưa đủ để chứng minh bản tin còn tồn tại.
- Implementation — Trong CI dùng một event ID ngẫu nhiên, tắt khóa evidence trên stack tạm, chờ đúng nội dung trong DLQ, bật lại khóa trong finally và gửi lại một lần.
- Debugging — Nếu đã COMPLETED trong lúc khóa tắt, kiểm tra khả năng mô phỏng SSE-KMS. Nếu không thấy đúng bản tin, kiểm tra redrive và thời gian chờ. Không xóa bản tin khác.
- Verification — Xem kms-recovery.json, đối chiếu stage, restored, pending_and_dlq và archive_verified. Chờ CI. Chỉ xóa receipt sau khi so khớp nội dung, SHA-256, metadata, khóa và index.
- Lessons learned — CI 52935285484 thất bại ở quyền DisableKey và AWS-0123. Kết quả recovery độc lập với hai lỗi đó.

## 31/12/2026 — Cấp lại phiên khi bootstrap đã thoát
- Objective — Chứng minh mỗi client chỉ cần nguồn cấp phiên của chính nó.
- Fundamentals — Thu hồi khóa issuer ngăn xin phiên mới. Phiên STS đã cấp có thời hạn riêng.
- Implementation — Tách hai container tạm, mỗi container chỉ nhận CA và một tệp nguồn đọc riêng trên tmpfs. Kiểm tra đúng role, từ chối role khác, buộc SDK refresh với hạn STS gốc. Xóa khóa thử nghiệm rồi kiểm tra lại yêu cầu cấp phiên.
- Debugging — Trước đây một số kết quả bất thường chỉ được ghi JSON. Bây giờ thiếu mục hoặc sai kết quả đều làm bước STS thất bại. Lỗi chữ ký không thay thế AccessDenied khi kiểm tra sai quyền.
- Verification — CI 52977527718 trên f3a942c có 28 kết quả STS đúng và phục hồi qua DLQ thành công. Đối chiếu năm dòng issuer-lifecycle.jsonl ở run kế tiếp. Chưa xác nhận phép thử mới.
- Lessons learned — Chỉ chấp nhận kết quả theo phạm vi đã đo. Ba lần DisableKey vẫn thành công ngoài dự kiến và hai AWS-0123 vẫn mở.

## Compatibility 1400

AWS Emulator 1.0.1400 · [CI 52984310243](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52984310243) · artifact 18340042194

| Phép thử | Bằng chứng | Phạm vi kết luận |
|---|---|---|
| STS | 28/28 | AssumeRole, từ chối sai role, hết hạn thực và cấp lại |
| Issuer riêng | 5/5 | Hai client refresh, xóa khóa nguồn và từ chối hai yêu cầu mới |
| Worker, S3 SSE-KMS, DynamoDB | 30/36 | Lỗi ở ba lần DisableKey và ba lần khóa đổi trạng thái |
| Phục hồi | stage complete | PENDING, DLQ, bật lại khóa, replay và đối soát đạt |
| S3 access logging | Cấu hình đạt | Chưa thấy log trong 30 giây |

## 31/12/2026 — Khóa dependency Python
- Objective — Dừng build khi xuất hiện dependency ngoài danh sách.
- Fundamentals — Phiên bản cố định giúp tái lập lựa chọn gói. Hash được duyệt trước mới kiểm tra được nội dung tải về có đúng bản đã duyệt.
- Implementation — Kiểm tra cú pháp pin, chặn trùng tên sau chuẩn hóa, tải wheel theo danh sách rồi cài từ kho cục bộ. Docker cắt mạng khi cài. Chạy pip check và loại công cụ build khỏi runtime như trước.
- Debugging — Khi thiếu wheel, kiểm tra phiên bản Python, nền tảng musllinux hoặc manylinux và các dependency của extras. Giữ chế độ cài offline khi sửa lock.
- Verification — Năm danh sách khớp log cài đặt ở f7a2ca8. Cần xem CI mới để xác nhận build. Chưa kiểm tra hash bằng danh sách chuẩn.
- Lessons learned — Phân biệt danh sách đã cài ở một lần chạy với ràng buộc áp dụng cho lần build kế tiếp.


## 01/01/2027 — Offline build verified; gián đoạn Worker trước khi nhận event
- Objective — Kiểm tra API vẫn nhận event khi Worker dừng và dữ liệu được xử lý sau khi khởi động lại, không gửi lại.
- Fundamentals — Queue decoupling tách tốc độ và vòng đời producer/consumer. HTTP 202 xác nhận SQS nhận bản tin, không phải evidence đã lưu. Outage trước khi consume khác crash sau khi ghi S3.
- Implementation — Thêm tests/integration/probe_worker_restart.py và một bước devsecops.yml trước persistence; CI stop Worker, kiểm tra container không chạy, gửi HTTPS/JWT event ngẫu nhiên, xác minh index chưa có; start lại Worker, đợi COMPLETED, kiểm chứng bytes, SHA-256, metadata và SSE-KMS. Hai JSON chỉ lưu trạng thái; không ghi JWT, payload hay credential.
- Debugging — Nếu API không trả 202, kiểm tra SQS/API; nếu index xuất hiện khi Worker dừng, kiểm tra isolation; nếu không hoàn tất sau restart, xem Worker health và queue. Không resend hoặc tự tạo index để test xanh.
- Verification — [CI 52993076106](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/52993076106), SHA dd8ba5e: lock inventories và offline build PASS, OPA 54/54, E2E 12/12, apply 23, six images/SBOM PASS, recovery PASS. FS AWS-0123 x2, authorization 30/36 và aggregate FAIL. Artifact 18344875531 chỉ kiểm tra metadata. Candidate Worker downtime chưa chạy; không suy ra crash giữa transaction đã được kiểm chứng.
- Lessons learned — Nếu 202 đã trả nhưng Worker chưa chạy, client có cần gửi lại ngay không? Không, hàng đợi giữ event; phải xác minh xử lý eventual sau restart. Không đồng nhất queue durability local và production.

## 01/01/2027 — Emulator Phase B: so sánh A/B độc lập
- Objective — Xác định candidate 1.0.1529 có sửa lỗi KMS DisableKey mà không gây regression trên 1.0.1400.
- Fundamentals — So sánh cùng source, cùng gate và cùng provider; mỗi runner có state dùng một lần. Build OS/DB scan có thể thay đổi theo thời gian nên phải so sánh evidence thực tế, không giả định bitwise reproducibility.
- Implementation — Reusable DevSecOps workflow nhận boolean opt-in; workflow candidate riêng gọi cùng các job. Compose override chỉ thay build arg. Xác minh RPM version, user, executable hash, SHA commit và image ID trước apply; kiểm tra image ID trùng với scan. Giữ GPG, OPA, STS, authorization, recovery, image/FS gates.
- Debugging — Nếu RPM chưa có LTS hoặc signature không khớp, dừng; không bỏ xác minh. Nếu candidate authorization vẫn FAIL hoặc có regression, giữ baseline. Nếu S3 Control read-only probe vẫn lỗi, không đổi provider trong Phase B.
- Verification — 53005758607 xác nhận Worker downtime recovery và dependency locking không regression; artifact 18348529482, đọc log chưa giải nén ZIP. Shell syntax, 2 positive/5 negative test doubles, YAML wrapper/override PASS; A/B CI mới chưa hoàn tất.
- Lessons learned — Hai AWS-0123 vẫn làm aggregate đỏ, kể cả nếu DisableKey được sửa. Phân biệt compatibility, promotion và MVP acceptance; không thay security gate để làm xanh CI.

## 01/01/2027 — Phase B A/B evidence and decision
- Objective — Determine if 1.0.1529 remedies the KMS administrative authorization gap without regression.
- Fundamentals — Build identity and functional compatibility are distinct from authorization; identical failures on two versions are evidence, not a successful security gate.
- Implementation — Same source SHA 156299e5; independently verify actual signed RPM, executable hash, image ID and scan identity on both CI paths.
- Debugging — Both Worker JSON reports are identical (30/36); all three denied DisableKey attempts mutate the key. Both S3 Control read-only SDK probes return EndpointConnectionError. No evidence of candidate wiring failure, no redundant deny variants or downgrade of TLS verification.
- Verification — A 53058737819 artifact 18370826153, B 53058737951 artifact 18370886182. OPA 54/54, apply 23/23, E2E 12/12, STS 28/28, issuer lifecycle, image scans/SBOM, index KMS, logging configuration and both recovery experiments pass; AWS-0123 x2 and Worker authorization fail both. Read job logs, artifact ZIP not independently unpacked.
- Lessons learned — Completed experiment does not imply candidate accepted. Keep baseline, no promotion; continue only independent approved work and upstream remediation. Do not assert production IAM enforcement from emulator behavior.

## 01/01/2027 — Wheel hash pinning
- Objective — Reject package bytes that do not match reviewed SHA-256 pins, without changing versions.
- Fundamentals — Exact versions alone do not identify wheel bytes. Different platform wheels need distinct hashes. PyPI metadata cross-check is not a publisher signature or independent attestation.
- Implementation — Commit observed 58 wheel hashes, verify each against non-yanked official release metadata, use require-hashes for downloads and offline installs, pin pip/setuptools, install local project separately with no-deps and check offline dependency resolution. Keep network isolation and all security gates.
- Debugging — If metadata differs or a platform wheel is absent, stop and review; never replace hashes automatically to make CI green. Clean versus tampered wheel must differ only in bytes, not filename.
- Verification — A/B prior runs supplied wheel hashes. Candidate CI must verify PyPI metadata, clean wheel acceptance, tamper rejection, Docker offline installation, E2E and all gates. No claim of completed verification before evidence.
- Lessons learned — Hash pinning constrains artifact integrity, not package trustworthiness; OS packages and upstream emulator blockers remain separate.

## 01/01/2027 — Wheel provenance verified; Docker context regression fix
- CI 53083664885 on 529810e: both quality jobs PASS (164378986756 API 43 tests, 164378986710 Worker 25 tests), secrets PASS; logs confirm 58 wheel files across 56 PyPI releases verified, clean wheel accepted, tampered wheel rejected by pip require-hashes, pip check PASS. STEP 01 53083664888 and STEP 02 53083664896 install/test PASS but Docker build FAIL: /requirements-build.lock not found. STEP 03 53083664911 same build failure. Main/candidate local jobs still rebuilding Terraform at inspection; no final result claimed.
- Root cause: both service .dockerignore files use deny-all allowlists and omit requirements-build.lock despite tracked file and Dockerfile COPY. Add exact exception to both, leave all secret/cache exclusions and hash checks unchanged. Root integration context already permits tests/integration/**. No dependency versions/hashes, gates, IAM, emulator or provider changes. Static allowlist check only; actual offline build and regression pending new CI. Automation observed disabled, unchanged. No promotion.

## 01/01/2027 — Python hash locking and Docker context fix verified
- Executable 4def2445265312632ce677b732935843ea10d3f4; MVP 53084349389 completed FAIL, local 164381155847, artifact 18381437560 (metadata verified, ZIP not unpacked). STEP 01 53084349439 and STEP 02 53084349443 PASS. No separate STEP 03 or candidate run on this SHA; full MVP integration passed. Both quality jobs verified 58 wheels across 56 PyPI releases, clean/tampered wheel outcomes, pip check, 43 API and 25 Worker tests. Actual BuildKit network=none / require-hashes installs succeeded, OPA 54/54, apply 2+21, E2E 12/12 (37.64s), six image scans/SBOM, TLS, health, isolation, persistence and both recovery steps PASS.
- Remaining failures unchanged: two AWS-0123 MEDIUM and Worker authorization 30/36 (three DisableKey unexpected successes plus three state mutations); S3 Control EndpointConnectionError. No new regression or need to rerun unchanged code. Python wheel hash locking accepted for observed platforms, not signed publisher provenance or OS package locking. Preserve all gates and emulator/provider pins; no promotion. Automation disabled on inspection, unchanged. Notion pending.

## 01/01/2027 — OS package supply chain: milestone 0
- Objective: measure native package baseline and scanner coverage before creating approved artifact locks.
- Fundamentals: digest-pinned base vs mutable APK repositories, AL2023 versioned repository via system-release/overrides; inventory != input lock; RPM NEVRA and APK identity, key fingerprints vs key-file SHA-256.
- Implementation: isolated read-only inspection by exact image ID, base digest/layer-prefix check, native inventory and delta vs base, Trivy OS package comparison. No runtime mounts, no application changes. Tests for parser, redaction, missing scanner and version mismatch.
- Debugging: scanner may omit RPM key pseudo-packages; exclude only those from package comparison and retain them in native inventory. Investigate all other mismatches, never disable gate or invent artifact hashes. Config digests are not repository snapshot digests; cleaned caches may lack metadata.
- Verification: pending real CI, no local Docker execution performed. Read `os-package-baseline.json`, per-image native records and scan JSON. Baseline Python and Terraform supply chain already verified in 53084349389.
- Lessons: build input, observed output and vulnerability evidence have distinct meanings. Do not create locks from inventory alone or claim byte-reproducibility. Next phase per [plan](../STEP04-os-package-locking-plan.md).

## 02/01/2027 — M0 evidence review and M1 scaffold
- Objective — Accept M0 only from actual A/B evidence; implement reusable input-lock format without trusting observed package data as artifact hashes.
- Fundamentals — Three different base families: Alpine 3.25.1 vs 3.24.4, AL2023 releasever 2023.12.20261219. Versioned repo config not snapshot metadata; installed inventory is not lock. Manifest digest must come from reviewed independent input, not generated alongside the bundle.
- Implementation — Strict manifest identities and declared before/after transaction, source/metadata/key membership; candidate generator writes new file only; verifier rejects changed digest/bytes and unsafe members. Native signature/header verification and offline replay separate. Synthetic fixtures only, no real bundle or storage publication.
- Debugging — Actual ZIPs 18410774212 and 18411287089 contain six matching native/scanner inventories, differences only emulator version between A/B. No new regression. AL2023 repo_gpgcheck=0 is observed, not a signature waiver. Don't infer trusted RPM/APK SHA from scanner, installed DB or archive hash.
- Verification — M0 CI A 53159219356/B 53159218758, STEP03 53159218635. A/B OPA54, apply23, E2E12, 6 image scans/SBOM PASS; aggregate fails unchanged AWS-0123 and Worker 30/36. Both ZIPs read and parsed. M1 synthetic tests awaiting CI; long-term storage and reviewed real bundle open.
- Lessons — Byte integrity and source authenticity are independent gates. Lock bytes and approved manifest before build; independent native signing checks cannot be replaced by a key/hash shipped with candidate. Preserve existing gates. See [handoff](../STEP04-os-package-locking-plan.md).

## 02/01/2027 — M1 local content-addressed store
- Objective: safely import/reuse a local package archive against independently reviewed descriptor and manifest; never trust cache by name.
- Fundamentals: CAS identifies bytes by digest, not availability or publisher identity. Separate manifest/descriptor avoids recursive hash. USTAR-only flat files reduce parser surface; reject extension headers and unexpected member types before writing. Archive hash before parsing, per-member hash before acceptance.
- Implementation: bounded private snapshot; exact transport schema, archive/member sizes and hashes; strict USTAR headers, safe filenames, no archive modes/links; private staging, atomic no-overwrite object publication and fsync, fresh verification every use. No network. Linux owner-controlled filesystem assumption; not same-UID adversary proof or durable remote storage.
- Debugging: wrong digest, duplicate/extra/missing entry, unsafe source, corrupted cache and missing object must fail closed. Do not auto-repair by fetching latest or rewriting lock. Temporary rejected staging cleaned; successful verify staging caller cleans.
- Verification: c09483b manifest tests PASS both CI; new CAS 13 synthetic test methods + subcases pending CI. No actual vendor signature, header/solver replay or durable backup verification. Existing aggregate not accepted.
- Lessons: transport integrity != native signature authenticity != storage availability. Keep local test independent from publication permissions, runtime Dockerfiles and security gates. See storage proposal and plan for next steps.
