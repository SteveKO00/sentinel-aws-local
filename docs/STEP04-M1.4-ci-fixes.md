# M1.4 acquisition CI correction — 02/01/2027

## Observed failure

Candidate `f5f62dec4ae91fa2322107c79ccf1bcc7c58eceb`, [vendor acquisition run 53266821473](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53266821473), job 164958080111. M0 4/4, manifest 6/6, CAS 13/13 and acquisition guard 14/14 passed. Actual acquisition failed before resolving/downloading RPMs. Artifact 18452184178 was downloaded and read: stage `repository_root_metadata`, error type `Error`. Job traceback shows DNF MainConf destructor missing `tempfiles` and Base missing `_conf`, both consequences of incomplete initialization rather than the primary cause.

## Root cause and narrow correction

Pinned DNF 4.14.0 `MainConf.__init__` calls `dnf.yum.misc.getCacheDir()` for non-root users BEFORE callers can override cachedir. That function uses `dnf.const.TMPDIR` (`/var/tmp`) and creates a private temporary directory. The collector container had read-only root filesystem and only `/tmp` tmpfs. `/var/tmp` was therefore not writable. This explains the constructor failure at the point seen in CI.

Add only `/var/tmp:rw,nosuid,nodev,noexec,size=128m` to the disposable collector's tmpfs mounts. Preserve non-root UID/GID, read-only root filesystem, capabilities dropped, no-new-privileges, no runtime credentials/socket mounts, exact package/signature/checksum/TLS gates. Do not switch to root or remove the filesystem boundary. Collector package logic and runtime Dockerfiles unchanged.

Reference source, pinned version: [MainConf](https://github.com/rpm-software-management/dnf/blob/4.14.0/dnf/conf/config.py) and [getCacheDir](https://github.com/rpm-software-management/dnf/blob/4.14.0/dnf/yum/misc.py). This source-level diagnosis must still be confirmed by the next real CI execution.

## Verification and handoff

Local acquisition guard tests now 15/15; new regression test asserts both bounded tmpfs mounts and rootless isolation flags. Shell syntax and Python compile PASS. Tests remain offline/synthetic, not proof that RPM acquisition succeeds. Re-run only through the new fix commit, inspect the sanitized acquisition report and do not mark native verification complete until actual signatures/header checks and both negative controls pass.

Current [STATE](STATE.md) and [M1.4 handoff](STEP04-M1.4-al2023-acquisition.md) describe the larger candidate. This correction supplements their initial 14-test snapshot. No publication, settings, permission or default runtime changes. Existing MVP gates remain red for the historical IAM/KMS blockers; they are not repaired by this container initialization fix.
