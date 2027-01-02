# M1.4 acquisition CI corrections — 02/01/2027

## 1. Non-root DNF initialization

Candidate f5f62dec4ae91fa2322107c79ccf1bcc7c58eceb, [run 53266821473](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53266821473), job 164958080111. M0 4/4, manifest 6/6, CAS 13/13 and acquisition guards 14/14 passed. Artifact 18452184178 downloaded and read: repository_root_metadata stage, Error. MainConf destructor missing tempfiles and Base missing _conf were consequences of incomplete initialization.

Pinned DNF 4.14 MainConf calls getCacheDir for non-root before callers can override cachedir. It creates a private directory in /var/tmp. Read-only collector root had only /tmp tmpfs. Commit b4da6ce adds `/var/tmp:rw,nosuid,nodev,noexec,size=128m`, preserving non-root, read-only root, cap_drop ALL, no-new-privileges and native checks. No runtime change.

Sources: [MainConf](https://github.com/rpm-software-management/dnf/blob/4.14.0/dnf/conf/config.py), [getCacheDir](https://github.com/rpm-software-management/dnf/blob/4.14.0/dnf/yum/misc.py).

## 2. Metadata sack logfile parent

[Run 53267042463](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267042463), commit b4da6ce, job 164958773347, reached load_repository_metadata and failed OSError. Artifact 18453356913 downloaded and read; constructor errors gone, 15 guards and M0/manifest/CAS pass.

Pinned [dnf.sack._build_sack](https://github.com/rpm-software-management/dnf/blob/4.14.0/dnf/sack.py) creates cachedir but passes conf.logdir/hawkey.log directly to native Sack. Our /work/logs parent did not exist. Commit 3104338 precreates private cache/persist/logs under existing umask077. The following run reached transaction resolution, confirming this correction advanced the real execution. No mount, privilege, TLS, package or signature policy relaxation.

## 3. Official content-addressed RPM URLs

[Run 53267245786](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267245786), job 164959429598, artifact 18452189080 downloaded and read: `unapproved CDN URL` after resolving/comparing the exact transaction. This occurs before the first download; it is not a bad RPM signature. Native package URLs use vendor blobstore layout outside the initial /al2023/core-only path constraint.

Primary upstream example from the Amazon Linux signing-key report: https://github.com/rpm-software-management/rpm-sequoia/issues/58 . AL2023 repodata can express `/al2023/core/guids/<64hex>/x86_64/../../../../blobstore/<64hex>/<name>.rpm`. Only this exact grammar is canonicalized to `/al2023/blobstore/<64hex>/<name>.rpm` before transport. Direct canonical blobstore paths also accepted. The CDN authority and HTTPS requirement remain exact, percent escapes/credentials/query/fragment and all other traversal remain rejected. The blobstore digest must equal the repository's SHA256 checksum, and downloaded size/hash/native signature/header checks remain mandatory. Redirects are validated and canonicalized with the same rules. No wildcard host or unrestricted path bypass.

Local tests now 17/17, including precise vendor normalization, checksum-address mismatch, alternative traversal depth, encoded traversal and foreign host rejection; Python compile passes. This is offline validation, not a claim that real RPM download/native verification has passed. New CI must confirm the vendor URL/byte relationship.

## Handoff

Inspect the latest acquisition report before acceptance. Do not claim vendor signatures verified from guard tests. [STATE](STATE.md) and [M1.4 handoff](STEP04-M1.4-al2023-acquisition.md) describe the larger candidate; this correction log supersedes their initial 14-test/path snapshot. No publication, settings, permission or runtime change. Existing IAM/KMS blockers remain unrelated and visible. Follow-up acquisition must continue to fail closed on any genuine source/digest/signature mismatch.
