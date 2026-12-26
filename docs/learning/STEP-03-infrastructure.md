# STEP 03 — Infrastructure learning journal

## Run 51979209657 — S3 Control endpoint resolution

- Objective: provision local S3 without real AWS.
- Fundamentals: Terraform provider translates resources into AWS API calls. SDK endpoint rules can add account IDs to hostnames; S3 path style does not control S3 Control.
- Implementation: pin local provider 6.22.0 before S3 Control tagging change in 6.23.0. Keep all security controls.
- Debugging: DNS lookup of account-prefixed loopback failed. Official emulator docs confirm S3 Control limitation; upstream issue #56 reports compatible version. Do not disable TLS or bypass resource checks.
- Verification: previous run failed; new CI pending. Older provider requires security review before release.
- Lessons: validate is not apply; version compatibility must be tested. Question: why not simply set AWS_DISABLE_HOST_PREFIX_INJECTION? S3 Control account prefix is endpoint-rule behavior, not generic host-prefix injection.

Sources: https://github.com/SteveKO00/sentinel-aws-local/actions/runs/51979209657 ; https://github.com/aws/aws-emulator/issues/56 ; https://docs.aws.amazon.com/emulator/latest/userguide/point-sdk-to-emulator.html
