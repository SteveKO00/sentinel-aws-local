"""Disposable DynamoDB customer-managed KMS compatibility experiment."""
import json
import os
import re
import secrets
import time

from botocore.exceptions import BotoCoreError, ClientError

from bootstrap import client


def main():
    if os.environ.get("AWS_CA_BUNDLE") != "/runtime/ca.pem":
        raise RuntimeError("Local CA required")
    if client("sts").get_caller_identity()["Account"] != "000000000000":
        raise RuntimeError("Non-local account")
    kms, db = client("kms"), client("dynamodb")
    table = "sentinel-ddb-probe-" + secrets.token_hex(8)
    stages = ("CreateKey", "CreateTable", "DescribeTable", "PutItem", "GetItem")
    results = {}
    stage = stages[0]
    try:
        meta = kms.create_key(Description="Disposable DynamoDB KMS probe",
                              KeyUsage="ENCRYPT_DECRYPT",
                              KeySpec="SYMMETRIC_DEFAULT")["KeyMetadata"]
        key_id, arn = meta["KeyId"], meta["Arn"]
        if not re.fullmatch(r"[A-Za-z0-9-]{1,128}", key_id) or arn != f"arn:aws:kms:us-east-1:000000000000:key/{key_id}":
            raise RuntimeError("Unexpected local key")
        results[stage] = "api_success"
        stage = "CreateTable"
        db.create_table(TableName=table, BillingMode="PAY_PER_REQUEST",
                        AttributeDefinitions=[{"AttributeName":"id","AttributeType":"S"}],
                        KeySchema=[{"AttributeName":"id","KeyType":"HASH"}],
                        SSESpecification={"Enabled":True,"SSEType":"KMS","KMSMasterKeyId":arn})
        results[stage] = "api_success"
        stage = "DescribeTable"
        for _ in range(30):
            description = db.describe_table(TableName=table)["Table"]
            sse = description.get("SSEDescription", {})
            if description.get("TableStatus") == "ACTIVE" and sse.get("Status") == "ENABLED":
                break
            time.sleep(1)
        else:
            raise RuntimeError("Table or KMS encryption not ready")
        if sse.get("SSEType") != "KMS" or sse.get("KMSMasterKeyArn") != arn:
            raise RuntimeError("DynamoDB KMS metadata mismatch")
        results[stage] = "configuration_verified"
        stage = "PutItem"
        item = {"id":{"S":"probe"},"value":{"S":secrets.token_hex(16)}}
        db.put_item(TableName=table, Item=item)
        results[stage] = "api_success"
        stage = "GetItem"
        if db.get_item(TableName=table, Key={"id":{"S":"probe"}}, ConsistentRead=True).get("Item") != item:
            raise RuntimeError("DynamoDB round trip mismatch")
        results[stage] = "roundtrip_verified"
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
        results[stage] = {"status":"api_error","code":code if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",code) else "Unknown"}
    except BotoCoreError as exc:
        results[stage] = {"status":"client_error","type":type(exc).__name__}
    finally:
        for operation in stages:
            results.setdefault(operation, "not_run")
        print(json.dumps({"scope":"disposable_dynamodb_kms","results":results}, sort_keys=True))


if __name__ == "__main__":
    main()
