# M1.4 acquisition CI corrections — 02/01/2027

## 1. Non-root DNF initialization

Candidate `f5f62dec4ae91fa2322107c79ccf1bcc7c58eceb`, [vendor acquisition run 53266821473](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53266821473), job 164958080111. M0 4/4, manifest 6/6, CAS 13/13 and acquisition guard 14/14 passed. Acquisition failed before resolving/downloading RPMs. Artifact 18452184178 downloaded and read: stage repository_root_metadata, error type Error. Traceback shows MainConf destructor missing tempfiles and Base missing _conf, consequences of incomplete initialization.

Pinned DNF 4.14 MainConf calls getCacheDir for non-root before callers can override cachedir. That helper creates a private directory in /var/tmp. The container root was read-only and only /tmp had tmpfs. Commit b4da6ce adds only `/var/tmp:rw,nosuid,nodev,noexec,size=128m`. It keeps non-root, read-only root, cap_drop ALL, no-new-privileges and all native signature/hash/TLS checks. No root escalation or runtime change.

[MainConf source](https://github.com/rpm-software-management/dnf/blob/4.14.0/dnf/conf/config.py) and [getCacheDir source](https://github.com/rpm-software-management/dnf/blob/4.14.0/dnf/yum/misc.py).

## 2. Metadata sack initialization after first fix

[Run 53267042463](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267042463) on b4da6ce, job 164958773347, advanced to load_repository_metadata and failed with OSError. Artifact 18453356913 downloaded and read; previous constructor/destructor errors no longer appear. The 15 guard tests and existing M0/manifest/CAS tests passed.

Code review of pinned [dnf.sack._build_sack](https://github.com/rpm-software-management/dnf/blob/4.14.0/dnf/sack.py) shows it creates cachedir but directly passes `conf.logdir/hawkey.log` to the native Sack constructor. Our configured `/work/logs` parent was never created. The wrapper now precreates private cache/persist/logs directories under its existing umask 077, before entering the non-root container. This corrects a concrete missing prerequisite; the next CI must confirm it resolves the observed OSError, whose original message was intentionally not emitted.

No repository/source/package/hash/key change, no new mount or permission relaxation. Unit guard asserts all three private paths plus bounded tmpfs and rootless flags. Local 15/15 tests and shell syntax pass; native result pending.

## Handoff

Inspect next acquisition report before acceptance. Do not claim package signatures verified just because wrapper guards pass. Current [STATE](STATE.md) and [M1.4 handoff](STEP04-M1.4-al2023-acquisition.md) describe the larger candidate; this log supplements their initial 14-test snapshot. No publication, settings, permission or default runtime changes. Historical IAM/KMS blockers remain outside these collector initialization corrections.
