# STEP 04 — OS package supply chain: approved incremental plan and agent handoff

Status: M0 accepted from actual artifact readback; M1 schema/byte verifier candidate, CI and durable bundle trust/storage pending; no OS artifact lock accepted yet.
Decision: user approved execution of the revised plan on 01/01/2027. This is a STEP 04 implementation plan, not a new architecture ADR. Preserve ADR-001/002.

## 1. Starting evidence and constraints

- Starting HEAD: `5cf5183e90dfeca3d74042ba808e0424cb2143d4` (docs); last executable `4def2445265312632ce677b732935843ea10d3f4`.
- [MVP 53084349389](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53084349389): aggregate FAIL, Python 58 wheel hashes/56 releases, clean/tampered wheel, offline installation, OPA 54/54, apply 23, E2E 12/12, six image scans/SBOM, recovery and persistence PASS. Existing FS AWS-0123 MEDIUM x2 and Worker authorization 30/36 fail.
- [STEP 01](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53084349439) and [STEP 02](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53084349443) PASS. Artifact 18381437560 metadata verified, ZIP not independently extracted.
- Baseline emulator 1.0.1400; candidate 1.0.1529 did not fix KMS DisableKey or S3 Control. No promotion. Provider 6.22.0; Terraform CLI 1.17.3 with existing combined CI source rebuild.
- Only dev; no main, force push, AWS account/real AWS API, credential leakage, new service or security waiver. Public signed package/image downloads already permitted in build. Automation observed disabled; never change schedule or enabled status without request.
- Preserve Python hash locks and current patched toolchain. Do not combine OS locking with emulator/provider upgrade, distribution change, or weak-dependency minimization.

## 2. Threat model and definitions

A mutable repository can change package selection even with a pinned base. AL2023 normally selects a versioned repository, but inspect system-release, overrides and actual settings rather than assuming latest. Alpine branches must not be mixed. An installed package list is observed output, not approved build input. A locally calculated hash does not by itself establish vendor origin. A package DB checksum is not the SHA-256 of the downloaded artifact. Config digests are not repository snapshot digests. Public key file digests are not proof of individual package signature.

Maintain distinct records:
- Approved input: base digest/platform, OS/repository release or snapshot, trusted signing key identifiers, metadata digests, artifact name/identity/arch/SHA-256, complete transaction and expected inventory.
- Observed output: exact image ID, actual package inventory, native APK/RPM metadata, delta from base and scanner inventory.
- Security evidence: raw scan/SBOM, scanner/DB identity, advisory remediation, test results.

Build path never generates or rewrites approved locks. Update path fetches official artifacts, verifies native signatures and metadata, proposes reviewed lock/bundle, then runs independent builds. Reject missing artifacts, drift, untrusted signatures, mismatched hashes, unsupported platform, unexpected removal and network fallback. Do not disable native package verification.

## 3. Milestones (sequential)

| Milestone | Deliverable | Exit condition | Status |
| --- | --- | --- | --- |
| M0 baseline | Native OS inventories, repo config, base identity, scanner comparison | Six runtime/tool images and three base families measured; any differences reviewed | PASS: A/B evidence read |
| M1 lock schema and storage | Separate generator and verifier, immutable/content-addressed bundle proposal, trust model | Approved artifact manifest, stable storage/retrieval and negative tests; no auto-generation in builds | Partial: schema/verifier candidate, storage/native evidence pending |
| M2 AL2023 candidate | Explicit repository release, RPM NEVRA/hash/signature closure, offline transaction | Match expected inventory, emulator health and regression, no unexpected package removal | Pending |
| M3 Alpine Python | Lock APK transaction for Python family, context allowlist review | Offline OS install, Python locks/negative tamper and E2E intact | Pending |
| M4 Alpine Terraform | Separate Alpine base lock for stock and combined Terraform builds | Same approved OS input and package result, preserve Go binary identity gates | Pending |
| M5 integration | Independent clean builds, full scanner/SBOM/evidence and recovery | Same approved input and native package inventory, no new regression, all original gates remain | Pending |

M0 is read-only measurement; do not change any Dockerfile package transaction yet. M1 requires a storage decision: prefer repository release assets addressed by committed digest if permissions and retention/immutability are verified. Actions artifacts are temporary evidence only, not sufficient long-term storage. Do not publish a release or change repository settings unless approved. If unavailable, document blocker and stop promotion; no new artifact service or real S3. No secret/runtime data in package bundles.

## 4. M0 implementation and evidence

- `scripts/collect-os-package-baseline.py`: resolve each service's existing scanned image ID, read pinned Dockerfile FROM reference (combined Terraform CI), pull exact public digest for linux/amd64 and inspect three base images. Verify runtime layer prefix corresponds to pinned base. Inspect disposable containers with no network, no mounts, read-only root filesystem, all caps dropped and no-new-privileges; root UID only for reading package DB in these temporary inspection containers, not a change to application default user.
- Alpine: parse native installed package database name/version/arch/origin/DB checksum; capture repository config and trusted public key file SHA-256, apk version.
- AL2023: record NEVRA, public key pseudo-packages, system-release provides, releasever override, repo configuration hash and allowlisted fields, key file hashes, dnf/rpm inventory. Do not infer actual repository snapshot metadata from config. Package manager cache may be removed by existing Dockerfile.
- Compare native OS package identities with Trivy `Class=os-pkgs` and expected OS type; APK name/version, RPM name/epoch/version/release; preserve native arch separately, no architecture equality claim with Trivy. Exclude only RPM gpg-pubkey pseudo-packages from software comparison. Missing scanner inventory or differing set fails new evidence step, never bypass existing scans.
- `scripts/test-os-package-baseline.py`: parser, missing fields, scanner mismatch/missing and URL credential/query redaction cases. Run in CI before provision. Actual native queries and comparison not locally verified.
- Shared `.github/workflows/devsecops.yml` adds tests and collection after original scan, with E2E success prerequisite and independent of scan outcome. Original scan gates unchanged. New candidate wrapper may execute shared CI; no emulator promotion.
- Evidence in existing `security-evidence` artifact: `os-package-baseline.json`, `os-base-<id>.json`, six `<service>.os-inventory.json`, existing `<service>.scan.json`, `<service>.sbom.json` and image IDs. Inspect real artifact or log before acceptance. Missing/failed data is not PASS.

## 5. Later implementation rules

AL2023: inspect pinned image repository release and metadata. Pin explicit release, not latest. Verify full NEVRA closure including dependencies and any --allowerasing removal. Keep current weak dependency selection unless separate candidate approved. Native RPM signature checks and local package checks required; AWS emulator RPM signature remains separately verified with its existing fingerprint.
Alpine: use separate locks for Python and Terraform base families; retain verified base digest and initial inventory. Collect all new/replacement APK artifacts and signed metadata. Use native trusted verification of local packages; no --allow-untrusted, --nogpgcheck or dependency bypass. Do not assume repository preserves old APK versions.
Store content-addressed artifact bytes; verify all hashes and signature trust before offline install. Never silently regenerate locks during builds. Separate security update candidate from normal locked build. Missing package or new advisory blocks acceptance, not an automatic waiver.

## 6. Tests and acceptance

- Positive: exact trusted signed artifacts, matching SHA-256, architecture, expected transaction.
- Negative: changed bytes, wrong hash, changed hash but invalid native signature, untrusted signer, extra package, missing transitive artifact, wrong base digest/platform/repository metadata, unexpected removals and network fallback. Test hash and signature failure paths independently.
- Independent clean builds: same source/base/platform/approved bundle/config; no build cache reused as evidence. Match native inventory; record image digests and investigate differences. Inventory equality does not establish byte-identical images; do not claim otherwise.
- Vulnerability remediation: same pinned scanner and DB snapshot for baseline/candidate comparison, rescan with current database before acceptance; use vendor advisories/backports. No suppressions, ignore-unfixed, threshold changes or package DB deletion. Missing OS inventory is not zero findings.
- Preserve 58 Python wheel verification, tamper rejection, offline build, OPA, apply/E2E, STS, KMS authorization, TLS/isolation, six image scans/SBOM, recovery and persistence. Existing blockers still fail. OS milestone acceptance separate from overall MVP DoD; no promotion/main.
- Rollback with new dev commit and known source/base/lock/bundle, not mutable repo refresh. Re-scan rollback against current advisory DB.

## 7. Handoff for next agent

1. Read AGENTS.md, README, ARCHITECTURE, ADR-002, STATE, TASKS, LOCAL_RUNTIME, this plan and learning journal. Check dev HEAD, automation state and latest actual CI; no duplicate commits if another agent is working.
2. If M0 CI running, report evidence so far; do not re-run unchanged. If failed, read exact native/scanner discrepancy, correct root cause with narrow fix, preserve gates, commit dev and verify new run. Do not advance before M0 is supported.
3. If M0 matches, inspect actual artifact content (not just metadata) and record base family, release, package counts, repo settings and changes in STATE/TASKS and this plan. If artifact download unavailable, disclose limitation and arrange sanitized evidence output; do not invent counts or hashes.
4. M1 is next only after M0 review. Establish storage/retrieval permissions and retention, manifest schema, official metadata and key trust. Propose exact changes before any release publishing or repo settings modification. No actual package hashes may be inferred from installed DB or SBOM.
5. For every commit: record SHA, CI run, test evidence, remaining blockers and next action in STATE/TASKS and learning journal (Objective/Fundamentals/Implementation/Debugging/Verification/Lessons). Sync existing Notion hub when requested or per authorized automation; GitHub remains source of truth. No secrets. Do not call STEP 04 DONE while aggregate FAIL.

References: [AL2023 deterministic updates](https://docs.aws.amazon.com/linux/al2023/ug/deterministic-upgrades.html), [Alpine apk](https://wiki.alpinelinux.org/wiki/Alpine_Package_Keeper), [DNF configuration](https://dnf.readthedocs.io/en/latest/conf_ref.html), [Docker reproducible builds](https://docs.docker.com/build/building/reproducible-builds/), [ADR-002](adr/ADR-002.md).


## 02/01/2027 — M0 acceptance evidence (actual artifact readback)

Executable SHA 73b38dcc3b12ca5974cd2868205121240a514aeb. [Baseline 53159219356](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53159219356), job 164615722898, artifact [18410774212](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53159219356/artifacts/18410774212); [candidate 53159218758](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53159218758), job 164615720313, artifact [18411287089](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53159218758/artifacts/18411287089). Both completed FAIL due existing AWS-0123 x2 and Worker authorization 30/36. STEP 03 53159218635 PASS, 12 E2E (37.47s). Both collectors and 4 inventory unit tests PASS. ZIPs downloaded and inspected independently (64 members each, not merely metadata). ZIP SHA-256 respectively 214f4a3263f75e84dd7c5bdd7aca71efab7eb27eec9831f168cb60611bc1e598 and 011beff89bf3f18736cf2007d21bc92f2dc5c70318f39f5f233ef0b85e7553c1; these are downloaded evidence archive hashes, not package artifact locks.

| Family | Base OS / platform | Base native records | Runtime native / scanner software identities | Observed delta |
| --- | --- | --- | --- | --- |
| Alpine Python | 3.25.1, linux/amd64 | 29 | 29/29 each API, Worker, integration, bootstrap | 8 added/replaced, 8 removed/replaced |
| Alpine Terraform | 3.24.4, linux/amd64 | 39 | 39/39 | 10 added/replaced, 10 removed/replaced |
| AL2023 | 2023.12.20261219, linux/amd64 | 106 including one imported RPM key pseudo-package | 159 native records; 157/157 software identities, two keys excluded | 54 added/replaced including emulator RPM and its key, 1 removed (gnupg2-minimal); 52 OS packages added |

Both artifacts independently parsed: every image identity agrees with the scan image-ID file, native package sets equal scanner OS sets, base-layer-prefix evidence true, six scan JSONs each contain zero HIGH/CRITICAL findings. The five Alpine runtime native inventories (including architecture and APK DB checksum) are identical between A/B; AL2023 inventories differ only in aws-emulator version 1.0.1400 vs 1.0.1529. This is observed package inventory equality, not independent locked-input or bitwise reproducibility. A/B image IDs differ.

Python base apk-tools 3.0.12-r0, Terraform base 3.0.9-r0; both runtime apk-tools 3.0.15-r0. Python repositories https://cdn.alpinelinux.org/v3.25/{main,community}; Terraform https://dl-cdn.alpinelinux.org/alpine/v3.24/{main,community}. AL2023 dnf 4.14.0-1.amzn2023.0.9, rpm 4.16.1.3-29.amzn2023.0.10; system-release(releasever)=2023.12.20261219; no releasever override observed. AL2023 enabled amazonlinux mirrorlist https://cdn.amazonlinux.com/al2023/core/mirrors/$releasever/$basearch/mirror.list; gpgcheck=1, repo_gpgcheck=0, source/debug repos disabled. Repository config digests and key-file digests are recorded in base/runtime evidence, not resolved repository metadata snapshot hashes or package signatures.

Python-family updated APKs: apk-tools/libapk 3.0.12-r0 -> 3.0.15-r0, busybox/busybox-binsh/ssl_client 1.38.0-r9 -> 1.38.0-r13, musl/musl-utils 1.2.6-r7 -> 1.2.6-r9, sqlite-libs 3.54.1-r0 -> 3.54.1-r2. Terraform: apk-tools/libapk 3.0.9-r0 -> 3.0.15-r0, busybox/busybox-binsh/ssl_client 1.37.0-r31 -> 1.37.0-r35, musl/musl-utils 1.2.6-r3 -> 1.2.6-r5, libcrypto3/libssl3 3.5.9-r0 -> 3.5.10-r0, zlib 1.3.2-r1 -> 1.4-r0. Observed versions only; do not generate trusted hashes from this list. AL2023 OS transaction adds gnupg2 and dependencies, replaces gnupg2-minimal; retain exact NEVRA in ZIP inventory, separate emulator RPM and gpg-pubkey records from OS software lock.

Both runs: 58 PyPI wheel verification, OPA 54/54, apply 23, E2E 12/12 (A 37.62s/B 37.50s), six image scans/SBOM, STS 28/28, logging config 6/6, KMS recovery and Worker downtime verified; S3 Control EndpointConnectionError, three unexpected DisableKey successes and three key-state mutations persist. No new regression. M0 accepted; no promotion.

## M1 — Manifest and byte-verification scaffold (02/01/2027)

- `scripts/os_package_manifest.py`: schema v1 strict structure and pinned families/platform/base/reference/release; public HTTPS source allowlist, metadata/key file inventory, declared signer key reference, exact APK identity or RPM NEVRA, explicit before/after inventories (exclude RPM key pseudo-packages and separate emulator RPM), exact added/replaced artifact identities, explicit removal delta, size/SHA-256 for each file. Reject duplicate JSON fields, traversal, unexpected bundle members, missing files/symlinks, wrong platform/base/release/host and altered manifest or bytes. Manifest family settings fixed to observed M0; changes require reviewed code revision. AL2023 CDN host initially restricted to observed cdn.amazonlinux.com; actual resolved repository artifact URLs and metadata verification to be established in M2; do not loosen source allowlist blindly.
- `scripts/generate-os-package-candidate.py SPEC.json BUNDLE_DIR CANDIDATE.json`: explicit input spec (same manifest fields except size/sha256 per file), calculate bytes from pre-fetched local bundle, create new output exclusively outside bundle, label UNAPPROVED. No download, no auto-update, no approved lock created. Candidate spec identity and signer assertions are not proven by byte hashing.
- `scripts/verify-os-package-bundle.py MANIFEST.json BUNDLE_DIR --expected-sha256 REVIEWED_DIGEST`: requires external reviewed digest; no self-trust. Verifies manifest, file inventory and bytes, reports native_signatures_verified=false and transaction_replayed=false. Do not use this alone to install. Native signature and metadata verification against independent vendor trust anchors, actual package-header identity and offline solver/transaction replay are required in M2/M3/M4. Do not trust a key shipped in an unapproved bundle simply because it hashes correctly.
- `scripts/test-os-package-manifest.py`: synthetic fixtures cover success, tampered bytes, rewritten manifest, missing/extra/symlink, wrong base/platform/release/host/path/signer declaration, inventory mismatch, duplicate JSON, RPM identity and emulator exclusion. New mandatory CI test step; local unit execution not yet verified, CI pending. No Dockerfile changes.
- Storage proposal: repository is public; repo GET returned admin/push permission, release list empty, no immutable_releases field returned, and connected tool set lacks release creation/upload operations. No release or settings change performed. Long-term content-addressed bundle retention and retrieval must be explicitly approved and independently verified; use existing CI artifacts only for candidate/evidence, not long-term lock input. Do not publish binary assets or change repository settings without explicit approval. No real AWS or new storage service. If release approach unavailable, document alternative for user review.
- M1 partial implementation, not accepted: schema and byte verifier exist, no real signed package bundle, reviewed manifest digest, durable storage or native verification yet. M2 blocked until M1 storage decision and real artifact verification are available; M1 tests must pass first. No automatic promotion or approved lock generation from installed inventory.

## 02/01/2027 — Storage decision proposal (not approved for publication)

See [M1 storage proposal](STEP04-os-package-storage-proposal.md): GitHub Release assets plus local filesystem CAS/independent backup. Evaluate local import/verify first, preserve contents: read in normal CI. No publish or repository settings change authorized. M1 remains open; distinguish public distribution rights, independent manifest digest, native trust and availability. CI for c09483b still running at inspection except STEP03 PASS.
