import json
import secrets
from pathlib import Path

import boto3
from botocore.config import Config

ENDPOINT = "https://127.0.0.1:9297"
ROOT = Path("/runtime")


def client(service):
    return boto3.client(service, endpoint_url=ENDPOINT, region_name="us-east-1",
                        config=Config(proxies={}, s3={"addressing_style": "path"}))


def main():
    import os

    os.umask(0o077)
    assert client("sts").get_caller_identity()["Account"] == "000000000000"
    sqs = client("sqs")
    url = sqs.get_queue_url(QueueName="sentinel-events")["QueueUrl"]
    # Never follow an emulator-returned external host.
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    assert parts.scheme == "https" and parts.hostname == "127.0.0.1" and parts.port == 9297
    assert not parts.query and not parts.fragment and not parts.username
    jwt_secret = secrets.token_hex(32)
    common = f"APP_ENV=local\nAWS_ENDPOINT_URL={ENDPOINT}\nSQS_QUEUE_URL={url}\nAWS_REGION=us-east-1\n"
    iam = client("iam")
    for user, filename, extra in [
        ("sentinel-ingestion", "api.env", f"JWT_ISSUER=sentinel-local\nJWT_AUDIENCE=sentinel-api\nJWT_SECRET={jwt_secret}\n"),
        ("sentinel-worker", "worker.env", "EVIDENCE_BUCKET=sentinel-evidence\nEVIDENCE_TABLE=sentinel-index\n"),
    ]:
        keys = iam.create_access_key(UserName=user)["AccessKey"]
        assert not keys["AccessKeyId"].startswith(("AKIA", "ASIA"))
        (ROOT / filename).write_text(common + extra +
            f"EMULATOR_ACCESS_KEY_ID={keys['AccessKeyId']}\nEMULATOR_SECRET_ACCESS_KEY={keys['SecretAccessKey']}\n")
    (ROOT / "runtime.json").write_text(json.dumps({"queue": url, "jwt_secret": jwt_secret}))


if __name__ == "__main__":
    main()
