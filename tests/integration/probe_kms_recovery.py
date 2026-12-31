"""One controlled outage on the ephemeral CI stack, immediately before teardown."""
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from bootstrap import ENDPOINT, client
from botocore.exceptions import BotoCoreError, ClientError

BUCKET = "sentinel-evidence"
ACCOUNT = "000000000000"
TABLE = "sentinel-index"


def require(condition):
    if not condition:
        raise RuntimeError("Recovery invariant failed")


def local_queue(sqs, name):
    url = sqs.get_queue_url(QueueName=name)["QueueUrl"]
    parts = urlsplit(url)
    require(parts.scheme == "https" and parts.netloc == "127.0.0.1:9297")
    require(not parts.query and not parts.fragment and parts.path.endswith("/" + name))
    return url


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def wait_redrive(sqs, dlq, body, read_item, pending, timeout=180):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        item = read_item()
        if item and item != pending:
            raise RuntimeError("Unexpected index state during outage")
        messages = sqs.receive_message(QueueUrl=dlq, MaxNumberOfMessages=1,
                                       WaitTimeSeconds=2, VisibilityTimeout=180).get("Messages", [])
        for message in messages:
            # The earlier E2E conflict case can still be on this queue.
            if message["Body"] == body:
                require(read_item() == pending)
                return message["ReceiptHandle"]
    raise RuntimeError("No matching DLQ message")


def replay(sqs, queue, dlq, receipt, body, read_item, completed, verify, timeout=90):
    require(sqs.send_message(QueueUrl=queue, MessageBody=body).get("MessageId"))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if read_item() == completed:
            verify()
            response = sqs.delete_message(QueueUrl=dlq, ReceiptHandle=receipt)
            require(response["ResponseMetadata"]["HTTPStatusCode"] == 200)
            return
        time.sleep(1)
    raise RuntimeError("Replay did not complete")


def run(report):
    require(os.environ.get("SENTINEL_DISPOSABLE_CI") == "1")
    require(ENDPOINT == "https://127.0.0.1:9297" and os.environ.get("AWS_CA_BUNDLE") == "/runtime/ca.pem")
    require(client("sts").get_caller_identity()["Account"] == ACCOUNT)
    sqs, db, s3, kms = (client(name) for name in ("sqs", "dynamodb", "s3", "kms"))
    queue = local_queue(sqs, "sentinel-events")
    dlq = local_queue(sqs, "sentinel-dlq")
    require(queue == json.loads(Path("/runtime/runtime.json").read_text())["queue"])
    attrs = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["RedrivePolicy"])["Attributes"]
    policy = json.loads(attrs["RedrivePolicy"])
    require(int(policy["maxReceiveCount"]) == 3)
    require(policy["deadLetterTargetArn"] == f"arn:aws:sqs:us-east-1:{ACCOUNT}:sentinel-dlq")
    rule, = s3.get_bucket_encryption(Bucket=BUCKET)["ServerSideEncryptionConfiguration"]["Rules"]
    default = rule["ApplyServerSideEncryptionByDefault"]
    require(default["SSEAlgorithm"] == "aws:kms" and not rule.get("BucketKeyEnabled", False))
    arn = default["KMSMasterKeyID"]
    require(re.fullmatch(r"arn:aws:kms:us-east-1:000000000000:key/[A-Za-z0-9-]+", arn))

    def state():
        meta = kms.describe_key(KeyId=arn)["KeyMetadata"]
        require(meta["Arn"] == arn and meta["Description"] == "Sentinel evidence encryption")
        require(meta["Enabled"] == (meta["KeyState"] == "Enabled"))
        return meta["KeyState"]

    source, eid = "bot-recovery", "outage-" + secrets.token_hex(10)
    body = canonical({"source": source, "event_id": eid, "event_type": "execution.report",
                      "trace_id": "trace-recovery", "timestamp": "2026-01-01T00:00:00Z",
                      "schema_version": "1", "payload": {"quantity": 5}})
    digest = hashlib.sha256(body.encode()).hexdigest()
    identity = hashlib.sha256(canonical([source, eid]).encode()).hexdigest()
    obj = f"evidence/v1/{identity}.json"
    key = {"source": {"S": source}, "event_id": {"S": eid}}
    pending = key | {"state": {"S": "PENDING"}, "sha256": {"S": digest}, "s3_key": {"S": obj}}
    completed = pending | {"state": {"S": "COMPLETED"}}

    def read_item():
        return db.get_item(TableName=TABLE, Key=key, ConsistentRead=True).get("Item")

    def verify():
        response = s3.get_object(Bucket=BUCKET, Key=obj)
        with response["Body"] as stream:
            data = stream.read(len(body) + 1)
        require(data == body.encode() and hashlib.sha256(data).hexdigest() == digest)
        head = s3.head_object(Bucket=BUCKET, Key=obj)
        require(head["ServerSideEncryption"] == "aws:kms" and head["SSEKMSKeyId"] == arn)
        require(head["Metadata"]["sha256"] == digest and read_item() == completed)
        report["archive_verified"] = True

    require(state() == "Enabled" and read_item() is None)
    report["stage"] = "disable"
    try:
        kms.disable_key(KeyId=arn)
        require(state() == "Disabled")
        report["stage"] = "redrive"
        require(sqs.send_message(QueueUrl=queue, MessageBody=body).get("MessageId"))
        try:
            receipt = wait_redrive(sqs, dlq, body, read_item, pending)
        except RuntimeError:
            report["completed_during_outage"] = read_item() == completed
            raise
        require(state() == "Disabled")
        report["pending_and_dlq"] = True
    finally:
        # Restore even when a DescribeKey read failed after DisableKey.
        kms.enable_key(KeyId=arn)
        require(state() == "Enabled")
        report["restored"] = True
    report["stage"] = "replay"
    replay(sqs, queue, dlq, receipt, body, read_item, completed, verify)
    report["stage"] = "complete"


if __name__ == "__main__":
    result = {"stage": "preflight", "restored": False, "pending_and_dlq": False,
              "archive_verified": False}
    try:
        run(result)
    except (BotoCoreError, ClientError, RuntimeError, KeyError, TypeError, ValueError, OSError) as exc:
        result["error_type"] = type(exc).__name__
        raise SystemExit(1) from None
    finally:
        print(json.dumps(result, sort_keys=True))
