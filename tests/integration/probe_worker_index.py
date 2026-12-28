"""Compare worker runtime operations on the existing local index after E2E."""
import json
import os
import re
import secrets
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from bootstrap import client


def main():
    if os.environ.get("AWS_CA_BUNDLE") != "/runtime/ca.pem":
        raise RuntimeError("Local CA required")
    if client("sts").get_caller_identity()["Account"] != "000000000000":
        raise RuntimeError("Non-local account")
    env = dict(line.split("=", 1) for line in Path("/runtime/worker.env").read_text().splitlines() if line)
    if env["AWS_ENDPOINT_URL"] != "https://127.0.0.1:9297" or env["EVIDENCE_TABLE"] != "sentinel-index":
        raise RuntimeError("Unexpected runtime target")
    access = env["EMULATOR_ACCESS_KEY_ID"]
    if not access or access.startswith(("AKIA", "ASIA")):
        raise RuntimeError("Unexpected credential")
    db = boto3.client("dynamodb", endpoint_url="https://127.0.0.1:9297",
                      region_name="us-east-1", aws_access_key_id=access,
                      aws_secret_access_key=env["EMULATOR_SECRET_ACCESS_KEY"],
                      config=Config(proxies={}, ignore_configured_endpoint_urls=True))
    key = {"source":{"S":"ci-diagnostic"},"event_id":{"S":secrets.token_hex(16)}}
    table = "sentinel-index"
    results = {}
    stage = "PutItem"
    try:
        db.put_item(TableName=table, Item=key | {"state":{"S":"PENDING"}},
                    ConditionExpression="attribute_not_exists(#s) AND attribute_not_exists(event_id)",
                    ExpressionAttributeNames={"#s":"source"})
        results[stage] = "api_success"
        stage = "UpdateItem"
        db.update_item(TableName=table, Key=key, UpdateExpression="SET #st = :done",
                       ConditionExpression="#st = :pending",
                       ExpressionAttributeNames={"#st":"state"},
                       ExpressionAttributeValues={":done":{"S":"COMPLETED"},":pending":{"S":"PENDING"}})
        results[stage] = "api_success"
        stage = "GetItem"
        if db.get_item(TableName=table, Key=key, ConsistentRead=True)["Item"]["state"] != {"S":"COMPLETED"}:
            raise RuntimeError("Worker conditional roundtrip mismatch")
        results[stage] = "roundtrip_verified"
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
        results[stage] = {"status":"api_error","code":code if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",code) else "Unknown"}
        raise RuntimeError("Worker index operation failed") from None
    except BotoCoreError as exc:
        results[stage] = {"status":"client_error","type":type(exc).__name__}
        raise RuntimeError("Worker index client failed") from None
    finally:
        print(json.dumps({"scope":"worker_baseline_index","results":results},sort_keys=True))


if __name__ == "__main__":
    main()
