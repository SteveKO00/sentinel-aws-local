"""Validate Terraform-managed logging configuration, without claiming log delivery."""
import json
import os

from bootstrap import client
from probe_s3_access_logging import ACCOUNT, FLAGS, PREFIX

SOURCE = "sentinel-evidence"
TARGET = "sentinel-access-logs"


def main():
    if os.environ.get("AWS_CA_BUNDLE") != "/runtime/ca.pem":
        raise RuntimeError("Local CA required")
    if client("sts").get_caller_identity()["Account"] != ACCOUNT:
        raise RuntimeError("Non-local account")
    s3 = client("s3")
    results = {}
    for bucket in (SOURCE, TARGET):
        if s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"] != FLAGS:
            raise RuntimeError("Public access block mismatch")
    results["BlockPublicAccess"] = "configuration_verified"
    rule, = s3.get_bucket_encryption(Bucket=TARGET)["ServerSideEncryptionConfiguration"]["Rules"]
    if rule["ApplyServerSideEncryptionByDefault"] != {"SSEAlgorithm": "AES256"}:
        raise RuntimeError("Log encryption mismatch")
    results["TargetSSES3"] = "configuration_verified"
    if s3.get_bucket_versioning(Bucket=TARGET).get("Status") != "Enabled":
        raise RuntimeError("Log versioning mismatch")
    results["TargetVersioning"] = "configuration_verified"
    expected = {"Version": "2012-10-17", "Statement": [{
        "Sid": "AllowSourceLogDelivery", "Effect": "Allow",
        "Principal": {"Service": "logging.s3.amazonaws.com"},
        "Action": "s3:PutObject", "Resource": f"arn:aws:s3:::{TARGET}/{PREFIX}*",
        "Condition": {"ArnLike": {"aws:SourceArn": f"arn:aws:s3:::{SOURCE}"},
                      "StringEquals": {"aws:SourceAccount": ACCOUNT}},
    }]}
    if json.loads(s3.get_bucket_policy(Bucket=TARGET)["Policy"]) != expected:
        raise RuntimeError("Log policy mismatch")
    results["GetBucketPolicy"] = "configuration_verified"
    enabled = s3.get_bucket_logging(Bucket=SOURCE)["LoggingEnabled"]
    if enabled["TargetBucket"] != TARGET or enabled["TargetPrefix"] != PREFIX or enabled.get("TargetGrants"):
        raise RuntimeError("Log configuration mismatch")
    results["GetBucketLogging"] = "configuration_verified"
    if s3.get_bucket_logging(Bucket=TARGET).get("LoggingEnabled"):
        raise RuntimeError("Recursive logging")
    results["NoRecursiveLogging"] = "configuration_verified"
    print(json.dumps({"scope": "terraform_s3_logging_configuration", "results": results}, sort_keys=True))


if __name__ == "__main__":
    main()
