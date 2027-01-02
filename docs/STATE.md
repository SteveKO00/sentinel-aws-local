# Project State

## Current handoff — 02/01/2027

STEP 01–03 DONE; STEP 04 IN PROGRESS. GitHub remains the source of truth. Full earlier journal preserved byte-for-byte in [STATE history through 7f05b40](STATE-history-through-7f05b40.md). Current summary supersedes pending statements in historical snapshots, not their evidence.

Read [AGENTS](../AGENTS.md), [ADR-002](adr/ADR-002.md), [OS plan](STEP04-os-package-locking-plan.md), [storage proposal](STEP04-os-package-storage-proposal.md), [M1.4 handoff](STEP04-M1.4-al2023-acquisition.md), [CI correction log](STEP04-M1.4-ci-fixes.md) and [acquisition evidence](STEP04-M1.4-acceptance.md).

## Verified baseline and newly completed acquisition

| Source / Run | Result | Meaning |
| --- | --- | --- |
| 7f05b40 / [53248791776](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53248791776) | FAIL | Full MVP; existing AWS-0123 and KMS authorization blockers, CAS accepted |
| 7f05b40 / [53248791804](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53248791804) | FAIL | Emulator candidate; same blockers |
| 7f05b40 / [53248791800](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53248791800) | PASS | STEP03 regression |
| 3d4d592 / [53267699176](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699176) | PASS | Real AL2023 RPM acquisition, not installation/approved lock |
| 3d4d592 / [53267699111](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699111) | In progress at inspection | Quality PASS, new Gitleaks finding, local regression not yet final |
| 6f04448 / [53268040991](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53268040991) | FAIL (retained scanner exit) | Read-only finding-location diagnostic, no exclusion applied |

Baseline evidence: M0 tests4, manifest6, CAS13, OPA54, Terraform23, E2E12, Python58 wheel hashes, six scans/SBOM, native/scanner OS inventories, recovery and persistence passed. Existing Worker authorization is 30/36, not accepted. Baseline artifact18446608567 downloaded/read (64 members, ZIP SHA256 1a1d314deccb4b46551c05ffb148d3944e2c5d98503f25e66318a6d7568438c5).

Acquisition executable `3d4d59226023aad815108fafaccb2e9f0619e5f4`, job164960858992. Artifact [18452867961](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699176/artifacts/18452867961) downloaded and parsed independently: acquisition.json and identity.txt only; ZIP SHA256 aa3c26664bdc059e10d14531c5c756420236f9587fbc369356b6a17aed85085b. All 52 selected RPMs matched observed NEVRA, repository size/SHA256 and native signatures; total29,638,296 bytes. Signed by key ID d832c631 through the pristine-base key trusted by its measured SHA256. Empty-keyring NOKEY and modified-payload native digest rejections passed. Installed inventory unchanged. Existing4/6/13 tests and 17 acquisition guard tests passed in this run. Report approved_lock=false, transaction_replayed=false and repository_metadata_signature_verified=false are intentionally retained.

## Fixes completed

1. f5f62de introduced the isolated real vendor acquisition workflow, observed52/1 transaction constraint, native signature/header checks and sanitized evidence; no package install or publication.
2. b4da6ce fixed non-root DNF initialization by providing bounded noexec/nosuid/nodev /var/tmp tmpfs. Root filesystem remains read-only, capabilities dropped, non-root UID preserved.
3. 3104338 precreated private cache/persist/logs before native metadata Sack initialization.
4. 3d4d592 canonicalized only the exact official AL2023 blobstore URL grammar; binds the content-address digest to repository SHA256. No foreign host, arbitrary traversal, encoded path, query or weak TLS exception.
5. 6f04448 added read-only secret-finding metadata output without changing existing scanner rules, full-history scope or exit status.

Each collector correction followed a failed run and artifact inspection; no rerun of unchanged failing code was used as remediation. Details and exact run IDs are retained in the correction log. Runtime Dockerfiles, Python dependency locks, IAM, OPA, emulator1.0.1400 and provider6.22.0 remain unchanged.

## New Gitleaks finding — classified, gate not waived

Diagnostic run53268040991, job164961933875, identifies exactly one generic-api-key finding at scripts/al2023_acquisition.py:22 in commit f5f62dec4ae91fa2322107c79ccf1bcc7c58eceb. The line defines KEY_SHA256: the SHA256 of the public Amazon Linux signing-key file, not a token/private key/credential. This matches the key-file digest measured in baseline and checked during the successful native RPM run. See [public digest finding analysis](STEP04-public-key-digest-finding.md).

No gitleaksignore, allowlist, skip, rule removal, exit-code conversion, history rewrite or force push has been added. Renaming the current variable cannot remove a historical finding. The raw full-history secret gate therefore remains FAIL. A separately reviewed exact false-positive disposition is still needed if this historical public-checksum classification is to be reflected in scanner policy; do not invent a credential rotation or silently dismiss it.

## Remaining work and stop conditions

- Real AL2023 acquisition sub-milestone passed; M1 overall remains open. No approved package manifest/bundle, native APK verification, offline RPM transaction replay, durable retention/restore or reproducible image acceptance yet. Raw RPM scratch bytes were removed, not published or retained as released input.
- Verify final current regression workflows (3d4d592 MVP53267699111 and STEP0353267699123; 6f04448 MVP53268040910) before claiming no new full-stack regression. Do not reuse historical PASS as current evidence.
- Keep AWS-0123 MEDIUM x2, Worker DisableKey/state-mutation failures, S3 Control endpoint error and unconfirmed S3 log delivery visible. No role migration/emulator promotion.
- Resolve the public-checksum Gitleaks policy decision explicitly; current gate stays fail closed. All publication/tag/settings/permission changes still require separate authorization. Only dev, no main or force push. Automation unchanged (observed disabled).
- Next approved technical work is review of collected vendor evidence and actual package bundle/CAS preparation with independent trust, not automatic approval of generated hashes. Consult the handoff and storage restrictions first.
