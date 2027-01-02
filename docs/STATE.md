# Project State

## Current handoff — 02/01/2027

STEP 01–03 DONE; STEP 04 IN PROGRESS. GitHub remains the source of truth. Full earlier journal preserved byte-for-byte in [STATE history through 7f05b40](STATE-history-through-7f05b40.md). Current summary supersedes pending statements in historical snapshots, not their evidence.

Read [AGENTS](../AGENTS.md), [ADR-002](adr/ADR-002.md), [OS plan](STEP04-os-package-locking-plan.md), [storage proposal](STEP04-os-package-storage-proposal.md), [M1.4 handoff](STEP04-M1.4-al2023-acquisition.md), [CI correction log](STEP04-M1.4-ci-fixes.md) and [acquisition evidence](STEP04-M1.4-acceptance.md).

## M1.5 on dev · Local Alpine recovery verified, input approval pending

Executable [d022c71c6f895f9b9ce6f2159a4494f333c9cc18](https://github.com/SteveKO00/sentinel-aws-local/commit/d022c71c6f895f9b9ce6f2159a4494f333c9cc18). [Review packet, digests and restore procedure](STEP04-M1.5-alpine-lock-review.md) · [Alpine CI 53291106573](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106573) PASS · [AL2023 regression 53291106529](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106529) PASS.

| Candidate | CAS | Cold verification | CI artifact |
| --- | --- | --- | --- |
| [Python v3.25](../locks/os/candidates/alpine-python/manifest.json) | 11 files, 5,109,760 bytes | 8 APKs and 2 signed indexes | 18461889773 |
| [Terraform v3.24](../locks/os/candidates/alpine-terraform/manifest.json) | 13 files, 6,625,280 bytes | 10 APKs and 2 signed indexes | 18463071599 |

Both jobs passed 38 tests and 5 recovery failure controls per family. The original temporary stores were removed after copying the verified objects. Fresh processes restored separate CAS directories and reverified the native signatures offline. Both ZIPs were downloaded and checked. All six reports matched the Cloud runs byte for byte. The AL2023 bundle report from 18462478124 matched 18459253600. Local OS unit suites passed 67/67. The documented restore commands also reproduced all four restore and verify reports.

Local apk simulation selected the expected 8 and 10 upgrades. apk warned about a pending preupgrade, so actual execution and resulting inventories still need independent verification. Both descriptors remain unapproved. No package installation, runtime build input switch, redistribution or settings changes.

### Final regression for d022c71

[STEP03 53291106569](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106569) PASS. Job 165035546708 passed TLS, 12 E2E checks, isolation and disposable restart, with a nonfatal pytest cache permission warning.

| Emulator | Run | Local job | ZIP inspected |
| --- | --- | --- | --- |
| Default 1.0.1400 | [53291106549](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106549) FAIL | 165035546516 | 18465530690 |
| Candidate 1.0.1529 | [53291106612](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106612) FAIL | 165035546843 | 18464807045 |

Both jobs passed service quality, full-history Gitleaks, 58 Python wheel hashes, OPA 54/54, Terraform apply 2 + 21, E2E 12/12, recovery and persistence. Both downloaded ZIPs had 64 members, six SBOMs and zero HIGH/CRITICAL findings across six images. Baseline inventory matched M0. Only the emulator package version differed on the candidate. Both failed on two AWS-0123 MEDIUM findings and Worker KMS 30/36, with three unexpected DisableKey successes and three Enabled to Disabled mutations. S3 Control still returned EndpointConnectionError and delivery was unconfirmed after 30 seconds. No promotion.

## Earlier M1.4 evidence

[Detailed comparison and limits](STEP04-M1.4-vendor-evidence.md) · [Gitleaks approval](STEP04-public-key-digest-finding.md)

| Commit | Verification | Outcome |
| --- | --- | --- |
| 3ed31afc40b90a26c208dda1f3f99227f962a982 | [53282857167](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53282857167) | Secrets PASS. Both synthetic findings detected, 85 commits scanned. |
| d7792fa38a71b388f5e9178ca75bf32f9c2b74df | [53283235411](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283235411) | PASS. 48 tests, 56 USTAR members, 52 native RPM rechecks after CAS import in a fresh offline container. ZIP 18459253600 read and compared with local evidence. |
| bf757dae4080d53fe210a1eb96eac500271ba5fe | [53283719825](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283719825) | PASS. 9 tests per job. Python 8/8, Terraform 10/10 APKs and all four indexes passed native verification. ZIPs 18460460546 and 18458989941 read, reports byte-identical to separate local runs. |

## Follow-up regression

| Source | STEP03 | MVP | Security evidence ZIP |
| --- | --- | --- | --- |
| 3ed31af | [53282857136](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53282857136) PASS | [53282857167](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53282857167) FAIL | 18461750988 |
| 3ed31af, emulator 1.0.1529 | Same source | [53282857164](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53282857164) FAIL | 18460334586 |
| d7792fa | [53283235322](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283235322) PASS | [53283235366](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283235366) FAIL | 18462285247 |
| bf757da | [53283719771](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283719771) PASS | [53283719806](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283719806) FAIL | 18461566638 |

Earlier executable bf757da, MVP local job 165012095941. Both service quality jobs and full-history secrets passed. Verified 58 wheel files across 56 releases, OPA 54/54, Terraform apply 2 + 21 resources, 12 E2E tests, six scans and SBOMs, recovery and persistence. STEP03 job 165012095402 had one nonfatal pytest cache permission warning. The MVP evidence ZIP SHA-256 was `c43798c959dc357b6faee78de5e16b0e4dfacb56ef83413146cd4da8859ccfb6`.

All four follow-up ZIPs were downloaded and inspected. Each contained 64 members, six image scans with zero HIGH/CRITICAL findings and six SBOMs. The native inventories matched M0 on the default emulator. Only the emulator version differed on the candidate. All four runs had the same two failing local checks. The filesystem scan reported two AWS-0123 MEDIUM findings. Worker authorization matched 30/36 expected outcomes. DisableKey unexpectedly succeeded in all three cases and changed each key from Enabled to Disabled. S3 Control returned EndpointConnectionError and access-log delivery was unconfirmed after 30 seconds. No change to runtime roles or default emulator.

## Earlier regression and acquisition

| Source / Run | Result | Meaning |
| --- | --- | --- |
| 7f05b40 / [53248791776](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53248791776) | FAIL | Full MVP; existing AWS-0123 and KMS authorization blockers, CAS accepted |
| 7f05b40 / [53248791804](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53248791804) | FAIL | Emulator candidate; same blockers |
| 7f05b40 / [53248791800](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53248791800) | PASS | STEP03 regression |
| 3d4d592 / [53267699176](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699176) | PASS | Real AL2023 RPM acquisition, not installation/approved lock |
| 3d4d592 / [53267699111](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699111) | FAIL | Gitleaks, filesystem and Worker authorization failed. Both quality jobs passed. |
| 3d4d592 / [53267699123](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699123) | PASS | STEP03, including isolation and persistence |
| 6f04448 / [53268040910](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53268040910) | FAIL | Same three failures. API job 164961934314 also timed out during the TLS handshake in the PyPI metadata check. Both quality jobs passed again on all three follow-up commits with the original checks. |
| 6f04448 / [53268040991](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53268040991) | FAIL (retained scanner exit) | Read-only finding-location diagnostic, no exclusion applied |

Downloaded and inspected the earlier MVP artifacts 18454597556 and 18454443629. Both contained 64 files, six image scans with zero HIGH/CRITICAL, six SBOMs, three unexpected KMS admin successes and three Enabled to Disabled mutations. S3 Control returned EndpointConnectionError and logging delivery was not observed within 30 seconds.

Baseline evidence: M0 tests4, manifest6, CAS13, OPA54, Terraform23, E2E12, Python58 wheel hashes, six scans/SBOM, native/scanner OS inventories, recovery and persistence passed. Existing Worker authorization is 30/36, not accepted. Baseline artifact18446608567 downloaded/read (64 members, ZIP SHA256 1a1d314deccb4b46551c05ffb148d3944e2c5d98503f25e66318a6d7568438c5).

Acquisition executable `3d4d59226023aad815108fafaccb2e9f0619e5f4`, job164960858992. Artifact [18452867961](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699176/artifacts/18452867961) downloaded and parsed independently: acquisition.json and identity.txt only; ZIP SHA256 aa3c26664bdc059e10d14531c5c756420236f9587fbc369356b6a17aed85085b. All 52 selected RPMs matched observed NEVRA, repository size/SHA256 and native signatures; total29,638,296 bytes. Signed by key ID d832c631 through the pristine-base key trusted by its measured SHA256. Empty-keyring NOKEY and modified-payload native digest rejections passed. Installed inventory unchanged. Existing4/6/13 tests and 17 acquisition guard tests passed in this run. Report approved_lock=false, transaction_replayed=false and repository_metadata_signature_verified=false are intentionally retained.

## Fixes completed

1. f5f62de introduced the isolated real vendor acquisition workflow, observed52/1 transaction constraint, native signature/header checks and sanitized evidence; no package install or publication.
2. b4da6ce fixed non-root DNF initialization by providing bounded noexec/nosuid/nodev /var/tmp tmpfs. Root filesystem remains read-only, capabilities dropped, non-root UID preserved.
3. 3104338 precreated private cache/persist/logs before native metadata Sack initialization.
4. 3d4d592 canonicalized only the exact official AL2023 blobstore URL grammar; binds the content-address digest to repository SHA256. No foreign host, arbitrary traversal, encoded path, query or weak TLS exception.
5. 6f04448 added read-only secret-finding metadata output without changing existing scanner rules, full-history scope or exit status.

Each collector correction followed a failed run and artifact inspection; no rerun of unchanged failing code was used as remediation. Details and exact run IDs are retained in the correction log. Runtime Dockerfiles, Python dependency locks, IAM, OPA, emulator1.0.1400 and provider6.22.0 remain unchanged.

## Gitleaks historical finding resolved by explicit approval

Diagnostic run53268040991, job164961933875, identifies exactly one generic-api-key finding at scripts/al2023_acquisition.py:22 in commit f5f62dec4ae91fa2322107c79ccf1bcc7c58eceb. The line defines KEY_SHA256: the SHA256 of the public Amazon Linux signing-key file, not a token/private key/credential. This matches the key-file digest measured in baseline and checked during the successful native RPM run. See [public digest finding analysis](STEP04-public-key-digest-finding.md).

The owner approved the exact public checksum disposition with tests. One fingerprint in .gitleaksignore binds the original commit, path, rule and line. The mandatory test checks the historical source and rejects policy drift. A second copy and a synthetic token on the same file and line in new commits were both detected. A local control scan without the policy found exactly one matching fingerprint on bf757da. No rule removed, history rewritten or scan scope reduced.

## Remaining work and stop conditions

- STEP04 and M1 remain open. Local backup recovery passed for Alpine. Independent lock approval, durable off-host storage and restore, offline installation and image reproducibility remain open. AL2023 repository metadata has no verified signature. The CAS experiment used private temporary storage on a single runner.
- Next, independently review each candidate descriptor in the M1.5 packet, including both architecture fields for busybox-binsh. Establish retention, independent backup and a clean-machine recovery exercise before durable storage acceptance. Review redistribution terms and storage options before proposing any publication. Do not infer approval from acquisition hashes or advance to M2.
- Keep AWS-0123 MEDIUM x2, Worker DisableKey/state-mutation failures, S3 Control endpoint error and unconfirmed S3 log delivery visible. No role migration or emulator promotion.
- Only dev. No main or force push. Release, tag, settings and permission changes still need separate authorization. Automation unchanged.
