import hashlib
import json
import socket
import time
import urllib.request
from pathlib import Path

import jwt
import pytest
from botocore.exceptions import ClientError

from bootstrap import client

ROOT = Path("/runtime")


def wait_for(fn, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = fn()
            if value:
                return value
        except (OSError, ClientError):
            pass
        time.sleep(1)
    pytest.fail("Timed out waiting for local result")


def test_e2e():
    runtime = json.loads((ROOT / "runtime.json").read_text())
    assert client("sts").get_caller_identity()["Account"] == "000000000000"
    token = jwt.encode({"sub": "bot-local", "iss": "sentinel-local", "aud": "sentinel-api",
                        "exp": int(time.time()) + 600}, runtime["jwt_secret"], algorithm="HS256")
    event = {"source": "bot-local", "event_id": "integration-1", "event_type": "execution.report",
             "trace_id": "trace-local", "timestamp": "2026-01-01T00:00:00Z",
             "schema_version": "1", "payload": {"quantity": 1}}
    def submit(value):
        req = urllib.request.Request("http://127.0.0.1:8080/v1/events",
            data=json.dumps(value).encode(), headers={"Authorization": f"Bearer {token}",
            "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status == 202
    assert wait_for(lambda: submit(event))
    db = client("dynamodb")
    s3 = client("s3")
    key = {"source": {"S": event["source"]}, "event_id": {"S": event["event_id"]}}
    def completed():
        item = db.get_item(TableName="sentinel-index", Key=key, ConsistentRead=True).get("Item", {})
        return item if item.get("state") == {"S": "COMPLETED"} else None
    item = wait_for(completed)
    obj = item["s3_key"]["S"]
    original = s3.get_object(Bucket="sentinel-evidence", Key=obj)["Body"].read()
    assert json.loads(original) == event
    assert hashlib.sha256(original).hexdigest() == item["sha256"]["S"]
    assert submit(event)
    assert submit(event | {"payload": {"quantity": 2}})
    sqs = client("sqs")
    dlq = sqs.get_queue_url(QueueName="sentinel-dlq")["QueueUrl"]
    assert dlq.startswith("https://127.0.0.1:9297/")
    def redriven():
        messages = sqs.receive_message(QueueUrl=dlq, WaitTimeSeconds=2).get("Messages", [])
        return any(json.loads(m["Body"])["payload"] == {"quantity": 2} for m in messages)
    assert wait_for(redriven, 240)
    assert s3.get_object(Bucket="sentinel-evidence", Key=obj)["Body"].read() == original
    assert completed() == item
    assert s3.list_objects_v2(Bucket="sentinel-evidence", Prefix="evidence/v1/")["KeyCount"] == 1


def test_egress_denied():
    # No AWS endpoint is contacted. Numeric documentation-only IP avoids DNS.
    with pytest.raises(OSError):
        with socket.create_connection(("192.0.2.1", 443), timeout=2):
            pass
    # Internal bridge must not have a default IPv4 route.
    routes = Path("/proc/net/route").read_text().splitlines()[1:]
    assert not any(line.split()[1] == "00000000" for line in routes)
