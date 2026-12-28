import hashlib
import json
import socket
import ssl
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
    tls = ssl.create_default_context(cafile=str(ROOT / "api.crt"))
    def submit(value):
        req = urllib.request.Request("https://127.0.0.1:8080/v1/events",
            data=json.dumps(value).encode(), headers={"Authorization": f"Bearer {token}",
            "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5, context=tls) as response:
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
    rule, = s3.get_bucket_encryption(Bucket="sentinel-evidence")["ServerSideEncryptionConfiguration"]["Rules"]
    default = rule["ApplyServerSideEncryptionByDefault"]
    assert default["SSEAlgorithm"] == "aws:kms"
    assert not rule.get("BucketKeyEnabled", False)
    key_arn = default["KMSMasterKeyID"]
    assert key_arn.startswith("arn:aws:kms:us-east-1:000000000000:key/")
    head = s3.head_object(Bucket="sentinel-evidence", Key=obj)
    assert head["ServerSideEncryption"] == "aws:kms"
    assert head["SSEKMSKeyId"] == key_arn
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


def test_pending_recovery():
    runtime = json.loads((ROOT / "runtime.json").read_text())
    event = {
        "source": "bot-recovery",
        "event_id": "recovery-1",
        "event_type": "execution.report",
        "trace_id": "trace-recovery",
        "timestamp": "2026-01-01T00:00:00Z",
        "schema_version": "1",
        "payload": {"quantity": 5},
    }
    canonical = lambda value: json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    body = canonical(event)
    digest = hashlib.sha256(body).hexdigest()
    identity = hashlib.sha256(canonical([event["source"], event["event_id"]])).hexdigest()
    key = {"source": {"S": event["source"]}, "event_id": {"S": event["event_id"]}}
    obj = f"evidence/v1/{identity}.json"
    db, s3, sqs = client("dynamodb"), client("s3"), client("sqs")
    # Simulate interrupted worker after archiving but before index completion.
    db.put_item(TableName="sentinel-index", Item=key | {
        "state": {"S": "PENDING"}, "sha256": {"S": digest}, "s3_key": {"S": obj},
    }, ConditionExpression="attribute_not_exists(#s)", ExpressionAttributeNames={"#s": "source"})
    s3.put_object(Bucket="sentinel-evidence", Key=obj, Body=body, IfNoneMatch="*",
                  Metadata={"sha256": digest}, ContentType="application/json")
    sqs.send_message(QueueUrl=runtime["queue"], MessageBody=body.decode("ascii"))
    def completed():
        item = db.get_item(TableName="sentinel-index", Key=key, ConsistentRead=True).get("Item", {})
        return item if item.get("state") == {"S": "COMPLETED"} else None
    assert wait_for(completed)["sha256"]["S"] == digest
    assert s3.get_object(Bucket="sentinel-evidence", Key=obj)["Body"].read() == body
    with pytest.raises(ClientError) as rejected:
        s3.put_object(Bucket="sentinel-evidence", Key=obj, Body=b"overwrite", IfNoneMatch="*")
    assert rejected.value.response["Error"]["Code"] in {"412", "PreconditionFailed"}
    assert s3.get_object(Bucket="sentinel-evidence", Key=obj)["Body"].read() == body


def test_runtime_mount_read_only():
    # Assert the mount policy, not just the current UID permissions.
    mounts = Path("/proc/self/mountinfo").read_text().splitlines()
    runtime = [line.split() for line in mounts if line.split()[4] == "/runtime"]
    assert len(runtime) == 1
    assert "ro" in runtime[0][5].split(",")

@pytest.mark.parametrize(("port", "certificate"), [(8080, "api.crt"), (9297, "ca.pem")])
def test_tls_trust_required(port, certificate):
    trusted = ssl.create_default_context(cafile=str(ROOT / certificate))
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        with trusted.wrap_socket(raw, server_hostname="127.0.0.1") as conn:
            assert conn.version() in {"TLSv1.2", "TLSv1.3"}
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        with pytest.raises(ssl.SSLCertVerificationError):
            ssl.create_default_context().wrap_socket(raw, server_hostname="127.0.0.1")


def test_ingress_private_key_not_shared():
    assert not (ROOT / "api.key").exists()


@pytest.mark.parametrize("queue_name", ["sentinel-events", "sentinel-dlq"])
def test_queue_encryption_configuration(queue_name):
    # Verify API-visible configuration, not physical encryption in the emulator.
    sqs = client("sqs")
    url = sqs.get_queue_url(QueueName=queue_name)["QueueUrl"]
    assert url.startswith("https://127.0.0.1:9297/")
    attributes = sqs.get_queue_attributes(
        QueueUrl=url, AttributeNames=["SqsManagedSseEnabled"]
    )["Attributes"]
    assert attributes.get("SqsManagedSseEnabled") == "true"


def test_evidence_versioning_configuration():
    # API-visible configuration, not proof of durable version history.
    response = client("s3").get_bucket_versioning(Bucket="sentinel-evidence")
    assert response.get("Status") == "Enabled"


def test_index_pitr_configuration():
    # The disposable emulator cannot prove actual point-in-time restoration.
    response = client("dynamodb").describe_continuous_backups(
        TableName="sentinel-index"
    )
    assert (
        response["ContinuousBackupsDescription"]["PointInTimeRecoveryDescription"]
        ["PointInTimeRecoveryStatus"] == "ENABLED"
    )


def test_index_customer_managed_encryption():
    # Verify API metadata, not physical encryption or service grant enforcement.
    table = client("dynamodb").describe_table(TableName="sentinel-index")["Table"]
    sse = table["SSEDescription"]
    assert sse["Status"] == "ENABLED"
    assert sse["SSEType"] == "KMS"
    arn = sse["KMSMasterKeyArn"]
    assert arn.startswith("arn:aws:kms:us-east-1:000000000000:key/")
    rule, = client("s3").get_bucket_encryption(Bucket="sentinel-evidence")["ServerSideEncryptionConfiguration"]["Rules"]
    assert arn != rule["ApplyServerSideEncryptionByDefault"]["KMSMasterKeyID"]
