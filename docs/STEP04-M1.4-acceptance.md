# M1.4 — AL2023 acquisition evidence and remaining gates

02/01/2027. This records successful real RPM acquisition, not full OS lock/MVP acceptance. Preserve [ADR-002](adr/ADR-002.md), [OS plan](STEP04-os-package-locking-plan.md) and [storage proposal](STEP04-os-package-storage-proposal.md).

For subsequent results see [CAS and Alpine verification](STEP04-M1.4-vendor-evidence.md), the [approved historical checksum disposition](STEP04-public-key-digest-finding.md) and [current state](STATE.md).

## Real acquisition passed

Executable `3d4d59226023aad815108fafaccb2e9f0619e5f4`; [run 53267699176](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699176), job 164960858992, all steps PASS. Artifact [18452867961](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699176/artifacts/18452867961) downloaded and parsed independently: exactly acquisition.json and identity.txt, ZIP SHA256 `aa3c26664bdc059e10d14531c5c756420236f9587fbc369356b6a17aed85085b`.

- M0 4/4, manifest 6/6, Local CAS 13/13 and acquisition guard 17/17 passed in this run.
- 52 real RPMs downloaded, exactly the observed M0 install identities, one declared removal (gnupg2-minimal) in the resolved transaction. No installation was performed.
- Package bytes total 29,638,296. Repository checksum/size, native signature and RPM header NEVRA verified on each. All signer key IDs d832c631, verified in the separate key DB initialized with the pristine-base key whose file hash was independently pinned.
- Native negative controls passed: empty trust DB produced NOKEY rejection; a modified payload byte produced native digest rejection. Permission/network/parser errors are not accepted as substitutes for these outcomes.
- Installed RPM inventory unchanged; report status verified_acquisition_only, native_package_signatures_verified=true, repository_package_checksums_verified=true, approved_lock=false, transaction_replayed=false, repository_metadata_signature_verified=false.
- Release 2023.12.20261219. Mirrorlist SHA256 dc2d8091bd22c25fcbc3ad025e1fb02bfef27707c55c71b20b2584f84168000b. repomd.xml 3,691 bytes, SHA256 842ec42a37881c6fa1f1558701e3e4035f3b76e75384caa42dc4e8b0c988aa2a. Primary metadata 8,973,698 bytes, SHA256 950aead9cda2d4d38c0e385ba2c326c4104c3e76c6ab49e860569ab9a793ee29. This is an HTTPS-derived root linked by checksums, not a verified metadata signature.

## Failures fixed before successful run

See [CI correction log](STEP04-M1.4-ci-fixes.md). DNF needed bounded writable /var/tmp before configuration override; native Sack needed private logdir parent; official blobstore RPM URLs needed exact canonicalization and repository-digest binding. These changes preserved rootless read-only isolation, TLS, exact source authority and signature/hash/transaction checks. No blind rerun of unchanged failed code.

## Historical regression at initial inspection

Full MVP [53267699111](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699111), secrets job 164960858606, reports one Gitleaks finding. Its current command emits only a redacted count, no source location. Do not call the whole pipeline clean or assume this is a true credential or a false positive before inspecting location/rule. The new read-only diagnostic workflow runs the identical pinned scanner against full history and emits only RuleID/File/StartLine/EndLine/Commit, never Secret/Match/raw report. It preserves the original exit status, applies no allowlist or suppression and changes no existing gate. Public signing-key hash is a possible false positive, but not yet established by scanner evidence. Historical findings cannot be removed by a later source rename; no history rewrite or force push is allowed.

At inspection, both quality jobs PASS; full MVP local and STEP03 53267699123 still running. Final regression acceptance pending. Existing KMS authorization/AWS-0123 blockers remain independent of this new diagnostic.

## Historical handoff

Read current STATE, then this evidence and the actual diagnostic result. Resolve or explicitly record the Gitleaks finding without weakening the full-history gate. Do not publish a release, tag or package or change repository settings/permissions. OS bundle approval, durable retention/restore, vendor redistribution rights, real CAS materialization, Alpine package acquisition, offline transaction replay, image reproducibility and updated vulnerability remediation are still unaccepted. Raw RPM scratch files were deleted and not uploaded; this run does not create a durable approved package bundle.
