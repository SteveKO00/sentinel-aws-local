"""CI-only A/B diagnostic on the disposable index, after successful E2E."""
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from bootstrap import client

TABLE = "sentinel-index"
LOCAL_ARN = r"arn:aws:kms:us-east-1:000000000000:key/[A-Za-z0-9-]+"


def safe_call(results, stage, operation):
    try:
        operation()
        results[stage] = {"status": "verified"}
        return True
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
        results[stage] = {"status": "api_error", "code": code if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) else "Unknown"}
    except BotoCoreError as exc:
        results[stage] = {"status": "client_error", "type": type(exc).__name__}
    except (AssertionError, KeyError, RuntimeError):
        results[stage] = {"status": "verification_failed"}
    return False


def exercise(db, results, label):
    # Match the worker's exact conditional reserve and complete expressions.
    key = {"source": {"S": "ci-kms-diagnostic"}, "event_id": {"S": secrets.token_hex(16)}}
    digest = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
    archive = "evidence/v1/" + digest + ".json"
    item = key | {"sha256": {"S": digest}, "s3_key": {"S": archive}, "state": {"S": "PENDING"}}

    def reserve():
        db.put_item(TableName=TABLE, Item=item,
                    ConditionExpression="attribute_not_exists(#s) AND attribute_not_exists(event_id)",
                    ExpressionAttributeNames={"#s": "source"})

    def read(expected):
        assert db.get_item(TableName=TABLE, Key=key, ConsistentRead=True).get("Item") == expected

    def complete():
        db.update_item(
            TableName=TABLE, Key=key, UpdateExpression="SET #st = :completed",
            ConditionExpression="sha256 = :digest AND s3_key = :key AND (#st = :pending OR #st = :completed)",
            ExpressionAttributeNames={"#st": "state"},
            ExpressionAttributeValues={":digest": {"S": digest}, ":key": {"S": archive},
                                       ":pending": {"S": "PENDING"}, ":completed": {"S": "COMPLETED"}},
        )

    for stage, fn in (("reserve", reserve), ("read_pending", lambda: read(item)),
                      ("complete", complete),
                      ("read_completed", lambda: read(item | {"state": {"S": "COMPLETED"}}))):
        if not safe_call(results, label + "." + stage, fn):
            return False
    return True


def main():
    if os.environ.get("SENTINEL_DISPOSABLE_CI") != "1" or os.environ.get("AWS_CA_BUNDLE") != "/runtime/ca.pem":
        raise RuntimeError("Disposable CI and local CA required")
    if client("sts").get_caller_identity()["Account"] != "000000000000":
        raise RuntimeError("Non-local account")
    env = dict(line.split("=", 1) for line in Path("/runtime/worker.env").read_text().splitlines() if line)
    access = env["EMULATOR_ACCESS_KEY_ID"]
    if (env["AWS_ENDPOINT_URL"] != "https://127.0.0.1:9297" or env["EVIDENCE_TABLE"] != TABLE
            or not access or access.startswith(("AKIA", "ASIA"))):
        raise RuntimeError("Unexpected local worker target or credential")
    worker = boto3.client("dynamodb", endpoint_url="https://127.0.0.1:9297", region_name="us-east-1",
                          aws_access_key_id=access, aws_secret_access_key=env["EMULATOR_SECRET_ACCESS_KEY"],
                          config=Config(proxies={}, ignore_configured_endpoint_urls=True,
                                        connect_timeout=2, read_timeout=5,
                                        retries={"total_max_attempts": 1}))
    db, kms = client("dynamodb"), client("kms")
    results = {}
    try:
        if not exercise(db, results, "baseline.provisioner"):
            raise RuntimeError("Provisioner baseline failed")
        if not exercise(worker, results, "baseline.worker"):
            raise RuntimeError("Worker baseline failed")
        arn = None

        def create_key():
            nonlocal arn
            # Match the rejected Terraform candidate's account delegation policy.
            policy = {"Version": "2012-10-17", "Statement": [
                {"Effect": "Allow", "Principal": {"AWS": "arn:aws:iam::000000000000:root"},
                 "Action": "kms:*", "Resource": "*"}]}
            arn = kms.create_key(Description="Disposable index A/B diagnostic",
                                 KeyUsage="ENCRYPT_DECRYPT", KeySpec="SYMMETRIC_DEFAULT",
                                 Policy=json.dumps(policy))["KeyMetadata"]["Arn"]
            assert re.fullmatch(LOCAL_ARN, arn)

        if not safe_call(results, "create_key", create_key):
            return
        if not safe_call(results, "update_table", lambda: db.update_table(
                TableName=TABLE, SSESpecification={"Enabled": True, "SSEType": "KMS", "KMSMasterKeyId": arn})):
            return

        def verify_encryption():
            for _ in range(30):
                table = db.describe_table(TableName=TABLE)["Table"]
                sse = table.get("SSEDescription", {})
                if (table.get("TableStatus") == "ACTIVE" and sse.get("Status") == "ENABLED"
                        and sse.get("SSEType") == "KMS" and sse.get("KMSMasterKeyArn") == arn):
                    return
                time.sleep(1)
            raise RuntimeError("Encryption metadata did not converge")

        if not safe_call(results, "verify_encryption", verify_encryption):
            return
        # Count only; never emit principals, tokens, grant IDs or keys.
        def grants():
            response = kms.list_grants(KeyId=arn, Limit=100)
            results["grant_count"] = len(response.get("Grants", []))
            results["grant_count_truncated"] = bool(response.get("Truncated", False))

        safe_call(results, "list_grants", grants)
        exercise(db, results, "encrypted.provisioner")
        exercise(worker, results, "encrypted.worker")
    finally:
        print(json.dumps({"scope": "disposable_index_kms_ab", "results": results}, sort_keys=True))


if __name__ == "__main__":
    main()
