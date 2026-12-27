"""Assert memory-only behavior against the restarted emulator, with a local account guard."""

import time

from bootstrap import client
from botocore.exceptions import BotoCoreError, ClientError

deadline = time.monotonic() + 15
while True:
    try:
        account = client("sts").get_caller_identity()["Account"]
        break
    except (BotoCoreError, ClientError):
        if time.monotonic() >= deadline:
            raise
        time.sleep(1)

assert account == "000000000000"
assert "sentinel-evidence" not in {bucket["Name"] for bucket in client("s3").list_buckets()["Buckets"]}
assert "sentinel-index" not in client("dynamodb").list_tables()["TableNames"]
assert not client("sqs").list_queues(QueueNamePrefix="sentinel-").get("QueueUrls")
print("Restart cleared S3, DynamoDB and SQS; emulator state is disposable")
