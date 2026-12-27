"""Disposable S3 SSE-KMS compatibility probe; never modifies evidence storage."""
import json
import os
import re
import secrets

from botocore.exceptions import BotoCoreError, ClientError

from bootstrap import client


def main():
    if os.environ.get("AWS_CA_BUNDLE") != "/runtime/ca.pem":
        raise RuntimeError("Local CA required")
    if client("sts").get_caller_identity()["Account"] != "000000000000":
        raise RuntimeError("Non-local account")
    kms, s3 = client("kms"), client("s3")
    bucket = "sentinel-kms-probe-" + secrets.token_hex(8)
    object_key = "probe/roundtrip"
    results = {}
    stages = ("CreateKey", "CreateBucket", "BlockPublicAccess", "PutBucketEncryption",
              "GetBucketEncryption", "PutObject", "HeadObject", "GetObject")
    stage = stages[0]
    try:
        metadata = kms.create_key(Description="Disposable SSE-KMS probe",
                                  KeyUsage="ENCRYPT_DECRYPT",
                                  KeySpec="SYMMETRIC_DEFAULT")["KeyMetadata"]
        key_id = metadata["KeyId"]
        arn = metadata["Arn"]
        if not re.fullmatch(r"[A-Za-z0-9-]{1,128}", key_id) or arn != f"arn:aws:kms:us-east-1:000000000000:key/{key_id}":
            raise RuntimeError("Unexpected local key")
        results[stage] = "api_success"
        stage = "CreateBucket"
        s3.create_bucket(Bucket=bucket)
        results[stage] = "api_success"
        stage = "BlockPublicAccess"
        flags = dict(BlockPublicAcls=True, IgnorePublicAcls=True,
                     BlockPublicPolicy=True, RestrictPublicBuckets=True)
        s3.put_public_access_block(Bucket=bucket, PublicAccessBlockConfiguration=flags)
        if s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"] != flags:
            raise RuntimeError("Public access configuration mismatch")
        results[stage] = "configuration_verified"
        stage = "PutBucketEncryption"
        s3.put_bucket_encryption(Bucket=bucket, ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {
                "SSEAlgorithm": "aws:kms", "KMSMasterKeyID": arn},
                "BucketKeyEnabled": False}]})
        results[stage] = "api_success"
        stage = "GetBucketEncryption"
        rule, = s3.get_bucket_encryption(Bucket=bucket)["ServerSideEncryptionConfiguration"]["Rules"]
        default = rule["ApplyServerSideEncryptionByDefault"]
        if default["SSEAlgorithm"] != "aws:kms" or default["KMSMasterKeyID"] != arn or rule.get("BucketKeyEnabled", False):
            raise RuntimeError("SSE-KMS configuration mismatch")
        results[stage] = "configuration_verified"
        stage = "PutObject"
        payload = secrets.token_bytes(32)
        s3.put_object(Bucket=bucket, Key=object_key, Body=payload)
        results[stage] = "api_success"
        stage = "HeadObject"
        head = s3.head_object(Bucket=bucket, Key=object_key)
        if head.get("ServerSideEncryption") != "aws:kms" or head.get("SSEKMSKeyId") != arn:
            raise RuntimeError("Default encryption metadata mismatch")
        results[stage] = "metadata_verified"
        stage = "GetObject"
        with s3.get_object(Bucket=bucket, Key=object_key)["Body"] as body:
            if body.read() != payload:
                raise RuntimeError("S3 round trip mismatch")
        results[stage] = "roundtrip_verified"
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
        results[stage] = {"status": "api_error", "code": code if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) else "Unknown"}
    except BotoCoreError as exc:
        results[stage] = {"status": "client_error", "type": type(exc).__name__}
    finally:
        for operation in stages:
            results.setdefault(operation, "not_run")
        # CI cleanup destroys the isolated disposable emulator, including probe resources.
        print(json.dumps({"scope": "disposable_s3_sse_kms", "results": results}, sort_keys=True))


if __name__ == "__main__":
    main()
