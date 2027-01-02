# Project State

## Current handoff — 02/01/2027

STEP 01–03 DONE; STEP 04 IN PROGRESS. GitHub is the source of truth. The full previous journal is preserved byte-for-byte in [STATE history through 7f05b40](STATE-history-through-7f05b40.md), in the same directory so relative links keep working. This current summary supersedes historical pending statements; it does not erase evidence or declare the MVP complete.

Read [AGENTS](../AGENTS.md), [ADR-002](adr/ADR-002.md), [OS plan](STEP04-os-package-locking-plan.md), [storage proposal](STEP04-os-package-storage-proposal.md) and the [M1.4 acquisition handoff](STEP04-M1.4-al2023-acquisition.md).

## Verified executable baseline

Source `7f05b4057179f6565866067372c36d29b2c16fe1` (Local CAS). Rechecked current dev HEAD and completed CI; no competing newer code at session start.

| Run | Result | Scope |
| --- | --- | --- |
| [53248791776](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53248791776) | FAIL | MVP; old filesystem and Worker authorization blockers |
| [53248791804](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53248791804) | FAIL | Emulator candidate; same blockers |
| [53248791800](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53248791800) | PASS | STEP 03 regression |

M0 tests 4/4, manifest tests 6/6, Local CAS tests 13/13 passed in both baseline/candidate. OPA 54/54, Terraform 23, E2E 12/12, Python 58 wheel hashes, six image scans/SBOM, OS native/scanner comparison, recovery and persistence passed. No CAS regression identified; do not rerun unchanged code to conceal unrelated failures.

Baseline artifact [18446608567](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53248791776/artifacts/18446608567) was downloaded and parsed in this session (64 members; ZIP SHA256 `1a1d314deccb4b46551c05ffb148d3944e2c5d98503f25e66318a6d7568438c5`). Native AL2023 base has 105 software identities after excluding the RPM key pseudo-package. Runtime excluding emulator/key records has 156. Delta: 52 RPM additions and removal of gnupg2-minimal. The key-file SHA256 and full epoch-aware transaction identities are measured evidence, not downloaded artifact hashes or an approved input lock.

## Changes implemented this session — M1.4 candidate

- Added an isolated AL2023 vendor acquisition experiment: `scripts/al2023_acquisition.py`, exact observed transaction fixture, CI wrapper, 14 offline guard tests and `.github/workflows/os-vendor-acquisition.yml`.
- Preserve pinned AL2023 base, repository release `2023.12.20261219`, DNF 4.14.0 / RPM 4.16.1.3 expectations and weak-dependency selection. Require exact M0 install/removal identities before fetching package bytes. No package install or scriptlet execution.
- Vendor key comes from the pristine digest-pinned base and must match the measured M0 SHA256; import into a separate empty key database. Require an explicit verified strong RPM signature AND payload SHA256, not merely exit code zero or a digest-only result. Check RPM header NEVRA against repository identity.
- Bound HTTPS mirror/package downloads, deny proxy use and off-CDN redirects in the explicit downloader; bind cached primary metadata to the separately fetched repomd checksum. Metadata root is HTTPS-derived, not claimed to be natively signed. Native DNF loads the sole configured official HTTPS base URL.
- Require actual NOKEY rejection using an empty keyring and native digest rejection of a one-byte-modified copy. Preserve installed RPM inventory. Emit sanitized report only; remove raw package/keydb scratch data on exit. No release asset or tag, no repository setting/permission change.
- Fixed an authoring-time cleanup defect in the new downloader: an existing `.partial` file must not be deleted if exclusive creation fails. Added regression test. This was not a claimed failure of the previously accepted CAS.

Local verification: Python compile, 14/14 offline unit tests (mock HTTP/signature outputs), shell syntax, workflow YAML and exact 52/1 observed transaction fixture passed. The tool workspace has no Docker and cannot resolve GitHub/CDN via shell; real DNF/native-RPM/network execution is delegated to the newly triggered CI, not claimed complete here. Existing runtime Dockerfiles, Python locks, IAM, OPA, emulator baseline 1.0.1400 and provider 6.22.0 are unchanged. Existing security gates remain unchanged; the new independent acquisition workflow must pass before M1.4 acceptance.

## Current blockers and next action

1. Inspect new acquisition CI `acquisition.json` stage/error and native negative controls. Fix the exact cause before any rerun; never bypass signatures, TLS, exact transaction or hash checks. No auto-update to latest repository.
2. M1.4 not accepted until actual 52 RPM verification succeeds. No approved manifest/bundle, native APK verification, offline transaction replay, durable package backup or reproducibility acceptance yet. Raw RPMs are not uploaded or retained as a public release by this experiment.
3. Existing AWS-0123 MEDIUM x2, Worker authorization 30/36 (three unauthorized DisableKey calls plus state mutations), S3 Control endpoint error and unconfirmed S3 log delivery remain. No upstream KMS fix is claimed, no IAM role migration or emulator promotion.
4. All publication and repository setting changes still require explicit approval. Only dev, no force push/main. Automation settings unchanged. Notion sync pending for this milestone.

CI run IDs for the new commit are to be recorded after the push is confirmed; do not confuse this candidate with the verified baseline above.
