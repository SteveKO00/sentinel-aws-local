# Gitleaks finding analysis — public signing-key checksum

Date: 02/01/2027. Status: false-positive classification supported by source/evidence; scanner gate remains FAIL and no exception applied.

## Actual scanner evidence

MVP run53267699111, secrets job164960858606, reported one leak with the default pinned Gitleaks8.30.1 full-history command. A separate read-only diagnostic was added in 6f04448f33fd661b6461a9822d960b6d0c467f8e, using the identical binary/checksum and full-history scan. It reports location metadata only, excludes Secret/Match/context and preserves the scanner exit status.

[Diagnostic 53268040991](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53268040991), job164961933875:

```json
{"RuleID":"generic-api-key","File":"scripts/al2023_acquisition.py","StartLine":22,"EndLine":22,"Commit":"f5f62dec4ae91fa2322107c79ccf1bcc7c58eceb"}
```

The exact source line is KEY_SHA256, storing the hash of `/etc/pki/rpm-gpg/RPM-GPG-KEY-amazon-linux-2023`. It is a public-file integrity constant, not authentication material. Its value was measured from M0 base/runtime evidence and used to verify the pristine base public key in [successful RPM run53267699176](https://github.com/SteveKO00/sentinel-aws-local/actions/runs/53267699176). Artifact18452867961 independently read confirms vendor_key_sha256 and native verification of52 RPMs. Public key-file hash: `664b632018bd84f9b249be7bd26937c560edb2f2bfc0cbc01ec5a7b4e06aad56`.

The default [Gitleaks8.30.1 generic-api-key rule](https://github.com/gitleaks/gitleaks/blob/v8.30.1/config/gitleaks.toml) uses credential-like identifiers plus an entropy threshold. The KEY_SHA256 identifier/value fits that heuristic. Classification is based on what the constant represents and actual native trust verification, not on simply wanting a green build.

## Actions taken and boundaries

- Confirmed location/rule/introducing commit from actual scanner output and fetched original source.
- Retained the original secret gate and diagnostic exit1; did not publish raw matched text or secret reports.
- No rule exclusions, file/commit skips, gitleaksignore, allowlist or suppression created. No history rewrite, force push or main change.
- Renaming the variable now is not remediation of a full-history finding. Rotating the public checksum would corrupt the trust pin and has no credential-revocation benefit.

## Explicit decision still open

A narrowly scoped, independently reviewed false-positive policy could bind the exact rule, original file/line context and known public-key checksum, with regression cases ensuring real secrets and changed values still fail. That would be a scanner-policy exception and has NOT been applied under the project's no-waiver constraint. Do not silently reduce history coverage or generic secret detection to remove this finding. Seek an explicit policy disposition before closing this gate; the rest of the project remains subject to the original security requirements.
