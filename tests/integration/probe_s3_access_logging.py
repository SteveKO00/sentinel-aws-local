"""Disposable S3 server access logging configuration and delivery probe."""
import json
import os
import re
import secrets
import time

from botocore.exceptions import BotoCoreError, ClientError

from bootstrap import client

ACCOUNT = "000000000000"
FLAGS = dict(BlockPublicAcls=True, IgnorePublicAcls=True,
             BlockPublicPolicy=True, RestrictPublicBuckets=True)
PREFIX = "access/evidence/"


def main():
    if os.environ.get("SENTINEL_DISPOSABLE_CI") != "1":
        raise RuntimeError("Disposable CI required")
    if os.environ.get("AWS_CA_BUNDLE") != "/runtime/ca.pem":
        raise RuntimeError("Local CA required")
    if client("sts").get_caller_identity()["Account"] != ACCOUNT:
        raise RuntimeError("Non-local account")

    s3, kms = client("s3"), client("kms")
    suffix = secrets.token_hex(8)
    source = "sentinel-log-source-" + suffix
    target = "sentinel-log-target-" + suffix
    object_key = "probe/" + secrets.token_hex(16)
    payload = b"disposable logging probe"
    results = {}
    stages = ("CreateBuckets", "BlockPublicAccess", "SourceSSEKMS", "TargetSSES3",
              "PutBucketPolicy", "GetBucketPolicy", "PutBucketLogging",
              "GetBucketLogging", "NoRecursiveLogging", "SourceRoundtrip",
              "ObserveDelivery")
    stage = stages[0]
    try:
        for bucket in (source, target):
            s3.create_bucket(Bucket=bucket)
        results[stage] = "api_success"

        stage = "BlockPublicAccess"
        for bucket in (source, target):
            s3.put_public_access_block(Bucket=bucket, PublicAccessBlockConfiguration=FLAGS)
            if s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"] != FLAGS:
                raise RuntimeError("Public access block mismatch")
        results[stage] = "configuration_verified"

        stage = "SourceSSEKMS"
        arn = kms.create_key(Description="Disposable S3 logging source",
                             KeyUsage="ENCRYPT_DECRYPT", KeySpec="SYMMETRIC_DEFAULT")["KeyMetadata"]["Arn"]
        if not re.fullmatch(r"arn:aws:kms:us-east-1:000000000000:key/[A-Za-z0-9-]+", arn):
            raise RuntimeError("Unexpected key ARN")
        s3.put_bucket_encryption(Bucket=source, ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {
                "SSEAlgorithm": "aws:kms", "KMSMasterKeyID": arn}, "BucketKeyEnabled": False}]})
        rule, = s3.get_bucket_encryption(Bucket=source)["ServerSideEncryptionConfiguration"]["Rules"]
        if rule["ApplyServerSideEncryptionByDefault"] != {"SSEAlgorithm": "aws:kms", "KMSMasterKeyID": arn} or rule.get("BucketKeyEnabled", False):
            raise RuntimeError("Source encryption mismatch")
        results[stage] = "configuration_verified"

        stage = "TargetSSES3"
        s3.put_bucket_encryption(Bucket=target, ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
        rule, = s3.get_bucket_encryption(Bucket=target)["ServerSideEncryptionConfiguration"]["Rules"]
        if rule["ApplyServerSideEncryptionByDefault"] != {"SSEAlgorithm": "AES256"}:
            raise RuntimeError("Target encryption mismatch")
        results[stage] = "configuration_verified"

        stage = "PutBucketPolicy"
        policy = {"Version": "2012-10-17", "Statement": [{
            "Sid": "AllowSourceLogDelivery", "Effect": "Allow",
            "Principal": {"Service": "logging.s3.amazonaws.com"},
            "Action": "s3:PutObject",
            "Resource": f"arn:aws:s3:::{target}/{PREFIX}*",
            "Condition": {
                "ArnLike": {"aws:SourceArn": f"arn:aws:s3:::{source}"},
                "StringEquals": {"aws:SourceAccount": ACCOUNT},
            },
        }]}
        s3.put_bucket_policy(Bucket=target, Policy=json.dumps(policy))
        results[stage] = "api_success"
        stage = "GetBucketPolicy"
        if json.loads(s3.get_bucket_policy(Bucket=target)["Policy"]) != policy:
            raise RuntimeError("Log delivery policy mismatch")
        results[stage] = "configuration_verified"

        stage = "PutBucketLogging"
        s3.put_bucket_logging(Bucket=source, BucketLoggingStatus={
            "LoggingEnabled": {"TargetBucket": target, "TargetPrefix": PREFIX}})
        results[stage] = "api_success"
        stage = "GetBucketLogging"
        enabled = s3.get_bucket_logging(Bucket=source)["LoggingEnabled"]
        if enabled["TargetBucket"] != target or enabled["TargetPrefix"] != PREFIX or enabled.get("TargetGrants"):
            raise RuntimeError("Logging configuration mismatch")
        results[stage] = "configuration_verified"
        stage = "NoRecursiveLogging"
        if s3.get_bucket_logging(Bucket=target).get("LoggingEnabled"):
            raise RuntimeError("Recursive logging enabled")
        results[stage] = "configuration_verified"

        stage = "SourceRoundtrip"
        s3.put_object(Bucket=source, Key=object_key, Body=payload)
        head = s3.head_object(Bucket=source, Key=object_key)
        if head.get("ServerSideEncryption") != "aws:kms" or head.get("SSEKMSKeyId") != arn:
            raise RuntimeError("Source object encryption mismatch")
        with s3.get_object(Bucket=source, Key=object_key)["Body"] as body:
            if body.read() != payload:
                raise RuntimeError("Source roundtrip mismatch")
        results[stage] = "roundtrip_verified"

        stage = "ObserveDelivery"
        # Never write synthetic log objects into the target ourselves. Logs are
        # best-effort; a bounded observation window is not proof of non-support.
        results[stage] = "not_observed_within_30s"
        deadline = time.monotonic() + 30
        seen = set()
        while time.monotonic() < deadline:
            page = s3.list_objects_v2(Bucket=target, Prefix=PREFIX, MaxKeys=100)
            for item in page.get("Contents", []):
                key = item["Key"]
                if key in seen:
                    continue
                seen.add(key)
                if not key.startswith(PREFIX):
                    raise RuntimeError("Unexpected log prefix")
                with s3.get_object(Bucket=target, Key=key)["Body"] as body:
                    sample = body.read(65536)
                # Match the generated source bucket and request object key in
                # the same log line; do not emit log bodies, identities or IDs.
                if any(source.encode() in line and object_key.encode() in line
                       and b"REST." in line for line in sample.splitlines()):
                    if s3.head_object(Bucket=target, Key=key).get("ServerSideEncryption") != "AES256":
                        raise RuntimeError("Delivered log encryption mismatch")
                    results[stage] = "matching_record_observed_sse_s3"
                    break
            if results[stage] == "matching_record_observed_sse_s3":
                break
            time.sleep(2)
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
        results[stage] = {"status": "api_error", "code": code if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) else "Unknown"}
    except BotoCoreError as exc:
        results[stage] = {"status": "client_error", "type": type(exc).__name__}
    except (KeyError, ValueError, RuntimeError):
        results[stage] = "verification_failed"
        raise RuntimeError("S3 logging probe verification failed") from None
    finally:
        for operation in stages:
            results.setdefault(operation, "not_run")
        print(json.dumps({"scope": "disposable_s3_access_logging", "results": results}, sort_keys=True))


if __name__ == "__main__":
    main()
