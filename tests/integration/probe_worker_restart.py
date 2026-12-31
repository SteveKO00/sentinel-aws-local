"""Disposable CI: accept an event while the Worker is stopped, then reconcile."""
import hashlib
import json
import os
import re
import ssl
import sys
import time
import urllib.request
from pathlib import Path

import jwt
from botocore.exceptions import BotoCoreError, ClientError

from bootstrap import ENDPOINT, client
from probe_kms_recovery import canonical, local_queue, require

ROOT = Path("/runtime")
BUCKET = "sentinel-evidence"
TABLE = "sentinel-index"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError("Unexpected redirect")


def run(phase, eid, report):
    require(os.environ.get("SENTINEL_DISPOSABLE_CI") == "1")
    require(ENDPOINT == "https://127.0.0.1:9297")
    require(os.environ.get("AWS_CA_BUNDLE") == "/runtime/ca.pem")
    require(client("sts").get_caller_identity()["Account"] == "000000000000")
    require(phase in {"submit", "verify"} and re.fullmatch(r"restart-[0-9a-f]{32}", eid))
    source = "bot-worker-restart"
    event = {"source": source, "event_id": eid, "event_type": "execution.report",
             "trace_id": "trace-worker-restart", "timestamp": "2026-01-01T00:00:00Z",
             "schema_version": "1", "payload": {"quantity": 7}}
    body = canonical(event).encode("ascii")
    digest = hashlib.sha256(body).hexdigest()
    identity = hashlib.sha256(canonical([source, eid]).encode("ascii")).hexdigest()
    obj = f"evidence/v1/{identity}.json"
    key = {"source": {"S": source}, "event_id": {"S": eid}}
    expected = key | {"state": {"S": "COMPLETED"}, "sha256": {"S": digest},
                      "s3_key": {"S": obj}}
    db, s3, sqs = (client(name) for name in ("dynamodb", "s3", "sqs"))
    runtime = json.loads((ROOT / "runtime.json").read_text())
    require(local_queue(sqs, "sentinel-events") == runtime["queue"])

    def read_item():
        return db.get_item(TableName=TABLE, Key=key, ConsistentRead=True).get("Item")

    if phase == "submit":
        require(read_item() is None)
        token = jwt.encode({"sub": source, "iss": "sentinel-local", "aud": "sentinel-api",
                            "exp": int(time.time()) + 120}, runtime["jwt_secret"], algorithm="HS256")
        tls = ssl.create_default_context(cafile=str(ROOT / "api.crt"))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                             urllib.request.HTTPSHandler(context=tls),
                                             NoRedirect())
        req = urllib.request.Request("https://127.0.0.1:8080/v1/events", data=body,
                                     headers={"Authorization": f"Bearer {token}",
                                              "Content-Type": "application/json"}, method="POST")
        with opener.open(req, timeout=5) as response:
            require(response.status == 202)
        report["api_accepted"] = True
        # No direct SendMessage, fabricated PENDING state or replay in this test.
        for _ in range(3):
            require(read_item() is None)
            time.sleep(1)
        require(read_item() is None)
        report["index_absent_while_stopped"] = True
    else:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            item = read_item()
            if item == expected:
                break
            require(item is None or item == (expected | {"state": {"S": "PENDING"}}))
            time.sleep(1)
        else:
            raise RuntimeError("Worker did not complete after restart")
        report["completed"] = True
        response = s3.get_object(Bucket=BUCKET, Key=obj)
        with response["Body"] as stream:
            data = stream.read(len(body) + 1)
        require(data == body and hashlib.sha256(data).hexdigest() == digest)
        rule, = s3.get_bucket_encryption(Bucket=BUCKET)["ServerSideEncryptionConfiguration"]["Rules"]
        default = rule["ApplyServerSideEncryptionByDefault"]
        require(default["SSEAlgorithm"] == "aws:kms")
        head = s3.head_object(Bucket=BUCKET, Key=obj)
        require(head["Metadata"]["sha256"] == digest and head["ServerSideEncryption"] == "aws:kms")
        require(head["SSEKMSKeyId"] == default["KMSMasterKeyID"] and read_item() == expected)
        report["archive_verified"] = True
    report["stage"] = "complete"


if __name__ == "__main__":
    result = {"stage": "preflight"}
    try:
        require(len(sys.argv) == 3)
        run(sys.argv[1], sys.argv[2], result)
    except (BotoCoreError, ClientError, RuntimeError, KeyError, TypeError, ValueError, OSError) as exc:
        result["error_type"] = type(exc).__name__
        raise SystemExit(1) from None
    finally:
        print(json.dumps(result, sort_keys=True))
