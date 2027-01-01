# STEP 04 — OS package supply chain: approved incremental plan and agent handoff

Status: milestone 0 implementation candidate; no OS artifact lock accepted yet.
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
| M0 baseline | Native OS inventories, repo config, base identity, scanner comparison | Six runtime/tool images and three base families measured; any differences reviewed | Candidate CI pending |
| M1 lock schema and storage | Separate generator and verifier, immutable/content-addressed bundle proposal, trust model | Approved artifact manifest, stable storage/retrieval and negative tests; no auto-generation in builds | Pending |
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
