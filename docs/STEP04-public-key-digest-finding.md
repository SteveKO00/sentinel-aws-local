# Gitleaks finding analysis — public signing-key checksum

Date: 02/01/2027. The owner approved one exact historical exception with negative controls. The original failure is preserved below.

## Actual scanner evidence

MVP run53267699111, secrets job164960858606, reported one leak with the default pinned Gitleaks8.30.1 full-history command. A separate read-only diagnostic was added in 6f04448f33fd661b6461a9822d960b6d0c467f8e, using the identical binary/checksum and full-history scan. It reports location metadata only, excludes Secret/Match/context and preserves the scanner exit status.

[Diagnostic 53268040991](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53268040991), job164961933875:

```json
{"RuleID":"generic-api-key","File":"scripts/al2023_acquisition.py","StartLine":22,"EndLine":22,"Commit":"f5f62dec4ae91fa2322107c79ccf1bcc7c58eceb"}
```

The exact source line is KEY_SHA256, storing the hash of `/etc/pki/rpm-gpg/RPM-GPG-KEY-amazon-linux-2023`. It is a public-file integrity constant, not authentication material. Its value was measured from M0 base/runtime evidence and used to verify the pristine base public key in [successful RPM run53267699176](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699176). Artifact18452867961 independently read confirms vendor_key_sha256 and native verification of52 RPMs. Public key-file hash: `664b632018bd84f9b249be7bd26937c560edb2f2bfc0cbc01ec5a7b4e06aad56`.

The default [Gitleaks8.30.1 generic-api-key rule](https://github.com/gitleaks/gitleaks/blob/v8.30.1/config/gitleaks.toml) uses credential-like identifiers plus an entropy threshold. The KEY_SHA256 identifier/value fits that heuristic. Classification is based on what the constant represents and actual native trust verification, not on simply wanting a green build.

## Initial investigation before approval

- Confirmed location/rule/introducing commit from actual scanner output and fetched original source.
- Retained the original secret gate and diagnostic exit1; did not publish raw matched text or secret reports.
- No rule exclusions, file/commit skips, gitleaksignore, allowlist or suppression created. No history rewrite, force push or main change.
- Renaming the variable now is not remediation of a full-history finding. Rotating the public checksum would corrupt the trust pin and has no credential-revocation benefit.

## Reviewed disposition on dev

On 02/01/2027 the owner explicitly approved the historical public checksum exception with tests. [Commit 3ed31af](https://github.com/SteveKO00/sentinel-aws-local/commit/3ed31afc40b90a26c208dda1f3f99227f962a982) adds exactly one [Gitleaks fingerprint](../.gitleaksignore). The fingerprint binds the entire commit SHA, file, rule and line. [The policy test](../scripts/test-gitleaks-policy.py) requires that exact file content and checks the complete historical assignment at line 22 using Git with replacement objects disabled. No other digest, commit, file or rule is exempted.

The test creates an isolated temporary repository and makes two commits at the same file and line. One repeats the public checksum and the other uses a freshly generated synthetic token. It requires exit 1 and both precise fingerprints from the pinned scanner. The temporary report is redacted and discarded. The full-history step remains mandatory after scanner installation even if the control fails. Policy-only edits now trigger the workflow.

[Run 53282857167](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53282857167) passed both controls and scanned 85 commits. The secrets jobs also passed on [d7792fa](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283235366) and [bf757da](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53283719806). On bf757da an independent local no-checkout clone with no active ignore file returned exactly the original fingerprint across 87 commits. The same pinned binary with the reviewed policy returned zero findings. Gitleaks 8.30.1, default rules, redaction and full Git history remain in effect. Future diagnostic runs also use the repository policy by default.
