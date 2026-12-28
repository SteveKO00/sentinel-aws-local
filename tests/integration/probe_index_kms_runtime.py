"""Verify the encrypted Terraform index with actual runtime credentials."""
import json
import os
import re
from pathlib import Path

import boto3
from botocore.config import Config

from bootstrap import client
from probe_index_kms_ab import exercise, LOCAL_ARN


def main():
    if os.environ.get("AWS_CA_BUNDLE") != "/runtime/ca.pem":
        raise RuntimeError("Local CA required")
    if client("sts").get_caller_identity()["Account"] != "000000000000":
        raise RuntimeError("Non-local account")
    env = dict(line.split("=", 1) for line in Path("/runtime/worker.env").read_text().splitlines() if line)
    access = env["EMULATOR_ACCESS_KEY_ID"]
    if (env["AWS_ENDPOINT_URL"] != "https://127.0.0.1:9297" or env["EVIDENCE_TABLE"] != "sentinel-index"
            or not access or access.startswith(("AKIA", "ASIA"))):
        raise RuntimeError("Unexpected worker target or credential")
    db = client("dynamodb")
    table = db.describe_table(TableName="sentinel-index")["Table"]
    sse = table["SSEDescription"]
    arn = sse["KMSMasterKeyArn"]
    if not re.fullmatch(LOCAL_ARN, arn) or sse["Status"] != "ENABLED" or sse["SSEType"] != "KMS":
        raise RuntimeError("Unexpected index encryption")
    worker = boto3.client("dynamodb", endpoint_url="https://127.0.0.1:9297", region_name="us-east-1",
                          aws_access_key_id=access, aws_secret_access_key=env["EMULATOR_SECRET_ACCESS_KEY"],
                          config=Config(proxies={}, ignore_configured_endpoint_urls=True,
                                        connect_timeout=2, read_timeout=5,
                                        retries={"total_max_attempts": 1}))
    results = {}
    try:
        provisioner_ok = exercise(db, results, "encrypted.provisioner")
        worker_ok = exercise(worker, results, "encrypted.worker")
        if not (provisioner_ok and worker_ok):
            raise RuntimeError("Encrypted index operation failed")
    finally:
        print(json.dumps({"scope": "terraform_index_kms_runtime", "results": results}, sort_keys=True))


if __name__ == "__main__":
    main()
