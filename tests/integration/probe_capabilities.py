"""Read-only local capability discovery; not proof of runtime authorization."""
import json
import os
import re

from botocore.exceptions import BotoCoreError, ClientError

from bootstrap import client


def probe(operation):
    try:
        operation()
        return {"status": "api_success"}
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
        return {"status": "api_error", "code": code if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) else "Unknown"}
    except BotoCoreError as exc:
        return {"status": "client_error", "type": type(exc).__name__}


def main():
    if os.environ.get("AWS_CA_BUNDLE") != "/runtime/ca.pem":
        raise RuntimeError("Local CA required")
    if client("sts").get_caller_identity()["Account"] != "000000000000":
        raise RuntimeError("Non-local account")
    operations = {
        "sts.GetCallerIdentity": lambda: client("sts").get_caller_identity(),
        "kms.ListKeys": lambda: client("kms").list_keys(Limit=1),
        "s3.GetBucketLogging": lambda: client("s3").get_bucket_logging(Bucket="sentinel-evidence"),
        "s3control.ListTagsForResource": lambda: client("s3control").list_tags_for_resource(
            AccountId="000000000000", ResourceArn="arn:aws:s3:::sentinel-evidence"
        ),
    }
    print(json.dumps({"scope": "read_only_discovery", "results": {
        name: probe(operation) for name, operation in operations.items()
    }}, sort_keys=True))


if __name__ == "__main__":
    main()
