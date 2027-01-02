# STEP 04 — M1 OS package bundle storage proposal

Date: 02/01/2027. Status: evaluated, proposed only; not an approved publication/storage configuration. User requested evaluation, no release publication or repository settings changes.

## Evidence and scope

HEAD evaluated: c09483b7a790000390d3e581096a5729309f0983. STEP 03 53246543155 PASS; MVP 53246543114 and emulator candidate 53246543120 in progress at inspection. M0 verified three families (Alpine Python 3.25, Alpine Terraform 3.24, AL2023 2023.12.20261219); observed transaction deltas 8, 10 and 52 OS packages respectively, not measured bundle sizes or approved input closure. M1 candidate schema and byte verifier are not native signature verification. Keep existing security gates, no architecture change, no actual AWS service, no IAM/emulator/provider changes.

Repository GET: public, default branch main, admin/push permissions returned, release listing empty, immutable_releases state not returned. Connector has no release creation or asset upload operation. These observations do not establish a publishing identity's effective release permissions. Existing workflow permissions contents: read, evidence retention 14 days. Do not change them for routine builds.

## Decision proposal

Use GitHub Release assets as durable distribution when separately approved, plus a filesystem content-addressed store (CAS) on developer machine and CI staging. Not a new runtime service. A local bundle can be copied by offline media and used without GitHub access during OS install. Keep independently backed-up copies, since digest identity and immutable releases do not guarantee availability; deletion/account loss are separate risks.

- Git: small independently reviewed manifest bytes, expected manifest SHA-256, separate transport descriptor with family/platform/base reference, source commit, exact release tag/asset name and ID once known, archive SHA-256, size, retention/recovery references. Do not trust checksum downloaded alongside mutable bundle. Avoid circular hashes: manifest hashes individual package/metadata/key files, descriptor hashes archive and manifest; descriptor stays outside archive. No archive self-hash.
- Release: one bundle per OS family and revision (proposed tag os-bundle-al2023-r0001; separate from application releases, never latest/main). Payload contains only approved original vendor APK/RPM bytes, necessary public metadata/signature material and notices. Manifest can be a separate asset or a copy in archive only with a predeclared extraction layout; existing verifier expects exactly the declared members inside bundle directory. No secrets, runtime state, private keys, or AWS emulator RPM by default; assess emulator distribution separately.
- Local CAS: proposed gitignored .local-os-packages/objects/sha256/<archive-digest>, verified read-only staging keyed by manifest digest. Import explicit local file or fetch explicit approved remote asset in preparation stage only. Verify archive size and digest before extraction, enforce member allowlist, reject duplicate/path traversal/absolute names, links/special files, oversized expansion and unexpected content, use new private temporary directory and atomic promotion. Reverify bytes on use, avoid shared writable staging/TOCTOU. Missing expected content fails closed, never resolve latest or fetch live packages during install. No destructive garbage collection of referenced revisions; independent backup and restore drill.
- Base images remain pinned by digest. OS bundle portability is not full air-gapped project reproducibility: base images, Python wheelhouse, Terraform source/provider inputs and other tooling have separate availability requirements. If required, preserve them separately subject to rights and verification.

## Alternatives

GitHub Release assets: preferred low-complexity distribution; official docs allow up to 1,000 assets and each under 2 GiB, no total release size or bandwidth limit stated. Measure actual candidate size. Immutable release protections apply after publication when enabled; assets/tag locked, attestation available; entire release can be deleted, so independent backup still required. No assumption setting is enabled.
Local CAS + independent backup: usable first for private/disposable M1 experiments, no publication required; not shared durable CI storage until recovery/access established. Hosted runner ephemeral cache alone is not durable.
GHCR/OCI: useful if larger number of revisions and registry-oriented reuse become necessary; digest references, but package deletion/access management still matters. Requires additional registry/client testing and publishing permissions, defer for MVP.
Git LFS: unnecessary Git coupling and quota management for binary bundles. Actions artifact/cache: candidate/evidence only; public retention maximum 90 days, currently evidence 14 days. Do not treat cache hits as provenance. Nexus/Artifactory or actual S3 out of scope.

## Publication prerequisites (not authorized this turn)

1. Verify M1 tests, independent vendor trust roots, actual artifact header identity, metadata and native signatures; compare exact transaction closure and offline replay. Verify redistribution terms for every artifact and required notices/source obligations before any public upload. Public repository release assets are public. Do not publish confidential material or restricted emulator binaries. If rights unclear, keep local authorized storage and seek approval.
2. Prepare candidate with no publishing credentials; obtain independently reviewed manifest and archive digests, signed/native evidence, package delta, advisory comparison and clean-build results. Store approved manifest and digest in reviewed dev commit. Existing known red MVP gates remain red; publication, if later approved, is distribution of a dependency bundle only, not MVP release or emulator promotion.
3. Obtain explicit user authorization for publication and any repository setting change. Verify immutable release setting read-only if possible. Prefer immutable releases if approved; if unavailable, do not label mutable assets immutable, require independent digest and documented deletion/availability handling. Never publish with latest resolution.
4. Prefer owner-operated GitHub UI/CLI for one-time publishing, or separately approved manual workflow with job-scoped contents: write and no unrelated permissions. Existing CI remains contents: read. Verify exact tag points to approved dev commit, not default main. Official release API warns that creation targeting a commit modifying workflows relative to default branch can require Workflows write; GITHUB_TOKEN cannot grant this. Do not grant broad scopes just to bypass restriction; use owner-reviewed authorized path and verify effective access. No long-lived token committed or requested in chat. Draft first, attach and verify all assets, publish only after separate explicit approval; verify tag, asset bytes/digests and immutable release attestation if enabled. Attestation proves release association, not vendor signatures.
5. Test cold retrieval from clean independent runner and local restore with no network during install, reverify archive/manifest/per-member digests, native signatures and transaction inventory. Corrupted/missing archive, changed descriptor, wrong tag/commit/platform/base, unexpected archive entry, untrusted signature, tampered bytes, incomplete dependency closure and unavailable remote must fail. Record bundle identity/size, scan/SBOM, same-input inventory, fresh vulnerability rescan and backup/restore evidence. No suppression or weakened gate.

## Next action and stop conditions

Read c09483b CI before changing code. If M1 synthetic tests pass, propose a storage-neutral local CAS import/verify prototype with synthetic archive tests and no release write; this does not establish real trusted package lock or durable shared storage. Review publication/storage and actual vendor artifact verification prerequisites with user before real release or settings changes. M1 remains incomplete until approved real input, durable retrieval/recovery, and native trust evidence; M2 not accepted or promoted. No automatic advancement or publication from a green test. Keep STATE/TASKS/learning and plan updated.

## Sources (official)

- https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases
- https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases
- https://docs.github.com/en/rest/releases/releases
- https://docs.github.com/en/rest/releases/assets
- https://cli.github.com/manual/gh_release_create
- https://cli.github.com/manual/gh_release_verify-asset
- https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry
- https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository

No release, tag, registry package, workflow permission, settings, artifact publication or runtime code changed by this proposal.

## 02/01/2027 — Local CAS prototype implementation (M1.2–M1.3)

User authorized local CAS only; publication/settings still prohibited. Manifest tests PASS on both c09483b workflows (aggregate pending). New `scripts/os_package_cas.py` exposes explicit `import` and `verify` operations, Linux owner-controlled filesystem only. No network or external libraries. Transport descriptor v1 is separate from the manifest and archive, fields exactly:

```text
schema: 1
format: ustar
family: alpine-python | alpine-terraform | al2023
platform: linux/amd64
base_reference: exact manifest base reference
manifest_sha256: reviewed manifest bytes digest
archive_sha256: reviewed archive bytes digest
archive_size: exact archive size in bytes
```

Supply descriptor digest from independently reviewed Git input. Do not compute it from an unreviewed downloaded descriptor and treat that as approval. Descriptor contains no release locator in local prototype; future remote transport requires separate reviewed locator/identity binding, no latest resolution. Archive contains exactly manifest-declared files, not descriptor/manifest itself. USTAR uncompressed only; names flat ASCII <=100 bytes, <=512 entries, <=512 MiB archive, <=2 MiB each manifest/descriptor. No PAX/GNU/sparse/links/dirs/special entries or extraction of archived attributes. Bounds provisional until real candidate sizing; do not loosen to accept invalid archive. Private snapshot is digested before header parsing; bounded explicit reads verify member hash and size, exact membership and zero padding/end. No tar extractall. CAS import uses atomic no-overwrite hardlink to verified snapshot and fsync; cached corruption fails rather than repair or redownload. Verify rechecks object and extracts into fresh private staging; does not reuse mutable staging. Read-only mode protects against accidental writes, not malicious same-UID processes; CAS root and its parent must be trusted/private, no shared writable directory. Linux no-follow input opens, rejects FIFO/nonregular. No automatic garbage collection.

Example only, once genuinely approved manifest/descriptor/USTAR exist (placeholders are not trusted values):

```sh
python3 scripts/os_package_cas.py import --store .local-os-packages \\
  --manifest REVIEWED-MANIFEST.json --descriptor REVIEWED-DESCRIPTOR.json \\
  --expected-descriptor-sha256 REVIEWED_DIGEST --archive REVIEWED-BUNDLE.tar
python3 scripts/os_package_cas.py verify --store .local-os-packages \\
  --manifest REVIEWED-MANIFEST.json --descriptor REVIEWED-DESCRIPTOR.json \\
  --expected-descriptor-sha256 REVIEWED_DIGEST
```

Verify returns unique bundle directory; caller owns cleanup of that staging directory after use. Result explicitly says native_signatures_verified=false and transaction_replayed=false. Do not install real packages based on transport verification alone. Synthetic tests now mandatory in shared CI; actual test execution pending. No actual package archive produced or published, no release/tag/settings/permissions changed. Real storage/recovery and native trust prerequisites remain. See STATE and plan.

## 02/01/2027 · Verified local Alpine storage boundary

[CI 53291106573](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53291106573) and Cloud verified two separate owner-controlled stores and fresh recovery after primary removal. [Runbook and input review](STEP04-M1.5-alpine-lock-review.md) describe the family-specific roots, descriptor pins, evidence, rejection controls and native trust. Local and CI storage share the original host's failure domain in each run. This is insufficient for a retention guarantee. Git contains candidate JSON only. No APK, index archive, release asset, token or CAS object is committed or uploaded to Actions. The next storage decision must address licensing, access, backup independence, retention and recovery from a new host.
