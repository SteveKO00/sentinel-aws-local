# STEP 04 — M1.4 AL2023 native RPM acquisition handoff

Date: 02/01/2027. For results after the initial proposal see [RPM acquisition](STEP04-M1.4-acceptance.md) and [network-isolated CAS verification](STEP04-M1.4-vendor-evidence.md). This supplements [the approved OS plan](STEP04-os-package-locking-plan.md) and [storage proposal](STEP04-os-package-storage-proposal.md). It does not authorize publication, settings changes, an approved lock, or runtime OS installation.

## Objective and prerequisites

Local CAS 13/13, manifest 6/6 and baseline parser 4/4 passed on `7f05b4057179f6565866067372c36d29b2c16fe1`, CI 53248791776 and 53248791804. STEP 03 53248791800 passed. Aggregate remains red due existing IAM/KMS blockers, not CAS. Continue independent supply-chain verification without reclassifying those failures.

This experiment downloads real AL2023 RPMs into disposable CI scratch storage, verifies native signatures/header identity/repository checksums, and tests explicit failure controls. It does NOT install any package or publish package bytes. Alpine is subsequent separate work; do not reuse the AL2023 logic as an APK verifier.

## Inputs, trust and exact transaction

- Base: `public.ecr.aws/amazonlinux/amazonlinux:2023@sha256:9e9af0f7601231ecd771b27e649d6a6e857f3b527d269950c648cc5eaf4cfa1f`, linux/amd64.
- Repository release: `2023.12.20261219`, not latest. DNF 4.14.0 and RPM 4.16.1.3 are checked rather than assuming current upstream API behavior.
- Source evidence: run 53248791776, artifact 18446608567; ZIP SHA256 `1a1d314deccb4b46551c05ffb148d3944e2c5d98503f25e66318a6d7568438c5`. Read the archive, not just its metadata. The observation JSON records all 52 additions, exact one removal, source IDs, and canonical baseline software inventory hash.
- `scripts/al2023-observed-transaction.json` is an observed transaction constraint. It has NO RPM artifact hashes and is NOT an approved lock. Epoch is retained; key pseudo-packages and the emulator RPM are excluded.
- Trusted key file is read only from the pristine base: `/etc/pki/rpm-gpg/RPM-GPG-KEY-amazon-linux-2023`; SHA256 `664b632018bd84f9b249be7bd26937c560edb2f2bfc0cbc01ec5a7b4e06aad56`. This is a transitive trust decision based on the previously pinned base and measured key file, not a claim of new publisher attestation. Never import a key downloaded alongside the candidate as self-authentication.

## Implemented flow

1. Verify explicit acquisition opt-in, platform, base inventory hash, system-release and native tool versions. Keep proxy environment absent.
2. Fetch the exact release mirrorlist with HTTPS and bounded size. Explicit downloader permits only `cdn.amazonlinux.com/al2023/core/`, validates every redirect and refuses credentials/query/fragment, traversal, encoded paths and non-HTTPS URLs.
3. Fetch repomd.xml separately, reject DTD/entities and malformed/duplicate primary records, require SHA256 and bounded metadata size. It is not a signed metadata root; report this limitation explicitly.
4. Use the native DNF API solely to load the one official repository and resolve gnupg2 with existing weak dependencies and allow-erasing semantics. Compare complete install/remove identities to M0 BEFORE fetching RPMs. No `do_transaction`, no `rpm -i`, no live runtime mounts.
5. Download each exact selected RPM with repository SHA256/size enforcement, a per-file 128 MiB cap and aggregate package cap 512 MiB. Use private exclusive temporary files; no overwrite or fallback to another version. DNF metadata uses its normal TLS transport for the single configured base URL; the script independently checks the cached root/primary against the separately fetched root digest.
6. Import only the validated base key into a fresh private RPM DB. Require successful `rpmkeys --checksig --verbose`, an explicit RSA/DSA SHA256-or-stronger signature line and a payload SHA256 success; reject NOKEY/BAD/unsigned/digest-only responses. Check RPM header NEVRA exactly against resolver identity.
7. Against one known-valid RPM, require an empty keyring to fail with NOKEY and a modified payload byte to fail with a native digest error. An arbitrary permission/parse/network exception is NOT negative-test acceptance.
8. Verify installed OS inventory unchanged. Report artifact names, identities, hashes/sizes, public sources, license/SRPM metadata, vendor key ID and negative-control outcomes. Report `approved_lock=false`, `transaction_replayed=false`, `repository_metadata_signature_verified=false`.

## CI isolation and publication boundaries

`.github/workflows/os-vendor-acquisition.yml` is a separate candidate workflow with `contents: read`; it runs existing M0/manifest/CAS tests, new offline guard tests, then the real acquisition. The usual MVP and STEP 03 workflows still trigger from scripts changes and keep all their gates; this new workflow cannot convert their red results to green. No branch protection/settings change.

`scripts/check-al2023-acquisition.sh` pulls only the pinned public base and runs a non-root, read-only container with all capabilities dropped, no-new-privileges, resource limits, and only collector/observation read-only mounts plus a private empty scratch directory. It mounts no .local, AWS credentials, Docker socket or application state. Network in this preparation container is for public package downloads, not an exception to the existing runtime egress isolation. No AWS account/API is used.

In the initial acquisition only `identity.txt` and sanitized `acquisition.json` were uploaded as 14-day CI evidence. Raw RPMs, key database and native logs are not uploaded or published; scratch files are removed on exit. Consequently this experiment does not establish durable storage or an offline replayable released bundle. Later approved acquisition/retention must fetch the same reviewed bytes again and reverify them. Package license fields are observations, not a completed redistribution-rights review.

## Verification and debugging

Local execution actually performed: Python compile, shell syntax, workflow YAML and 14 offline test methods with subcases passed. Tests cover digest-only false positive, weak/invalid signatures, payload-digest requirement, hostile URLs/redirects, metadata checksum linkage and duplicate records, mismatched download size/hash, cleanup, correct epoch, exact removal and emulator exclusion. HTTP/native outputs in these tests are mocks; they do not prove vendor availability or native signature enforcement.

An authoring-time defect was corrected before commit: cleanup initially risked deleting a pre-existing `.partial` file after exclusive create failed. It now deletes only the temporary file created by that invocation, with a regression test. No old CAS regression was invented or waived.

The workspace has no Docker and shell DNS access is unavailable; native DNF/RPM acquisition must be verified in CI. Failure report retains a sanitized stage, public package name where applicable, error type and controlled validation reason. Do not dump environment, credentials or arbitrary native logs to solve a failure.

On failure: inspect preflight/mirrorlist/repository_root_metadata/load_repository_metadata/resolve_transaction/download_and_verify_rpm/native_negative_controls. A package/version/source mismatch must stay a failure until investigated. Do not change observed identities, signing key, base digest, release, TLS or thresholds simply to make the candidate pass.

## Next-agent handoff and exit criteria

- Read current STATE and TASKS first; they supersede historical pending notes in the earlier plan. Full older STATE is retained in the same docs directory as STATE-history-through-7f05b40.md.
- Check latest dev HEAD and automation before edits. Inspect this workflow AND existing regression runs on the exact SHA. Avoid duplicate reruns without a root-cause change.
- Accept acquisition only when all 52 packages match M0 and pass repository checksum, native signature/header checks, explicit native negative controls and unchanged installed inventory. Record actual byte count/source URLs/key IDs/checksums and limits, not estimates.
- Then assess a reviewed candidate manifest, safe metadata preservation, actual CAS import and cold re-verification. None of the hashes generated by this experiment becomes approved merely because the same process verifies them.
- M2 offline replay, OS vulnerability remediation claims, Alpine acquisition, permanent package storage, redistribution review and reproducibility are separate pending work. Keep legacy KMS authorization/AWS-0123 failures visible. No M1 DONE, no emulator/provider promotion, no release/tag/settings change.

## Official technical references

- https://docs.aws.amazon.com/linux/al2023/ug/deterministic-upgrades.html
- https://dnf.readthedocs.io/en/latest/api_base.html
- https://dnf.readthedocs.io/en/latest/api_package.html
- https://dnf.readthedocs.io/en/latest/api_repos.html
- https://dnf.readthedocs.io/en/latest/api_transaction.html
- https://rpm.org/docs/4.20.x/man/rpmkeys.8.html (cross-check actual pinned RPM 4.16 behavior in CI; do not assume newer CLI semantics)
