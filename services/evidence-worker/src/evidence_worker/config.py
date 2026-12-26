import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import boto3
from botocore.config import Config

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "aws-emulator"})


def origin(url: str):
    try:
        parts = urlsplit(url)
        if (
            any(ord(c) <= 32 or ord(c) == 127 or c.isspace() for c in url)
            or any(c in url for c in "?#\\")
            or parts.scheme not in {"http", "https"}
            or parts.hostname not in LOCAL_HOSTS
            or parts.username is not None
            or parts.password is not None
            or not parts.port
        ):
            raise ValueError
        return parts.scheme, parts.hostname, parts.port
    except ValueError:
        raise ValueError("Explicit local emulator URL with port required") from None


@dataclass(frozen=True)
class Settings:
    endpoint: str
    queue_url: str
    bucket: str
    table: str
    access_key: str = field(repr=False)
    secret_key: str = field(repr=False)
    region: str = "us-east-1"

    def __post_init__(self):
        if (
            origin(self.endpoint) != origin(self.queue_url)
            or urlsplit(self.endpoint).path not in {"", "/"}
            or not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+",
                                urlsplit(self.queue_url).path)
        ):
            raise ValueError("Invalid emulator queue URL")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", self.bucket):
            raise ValueError("Invalid bucket name")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,255}", self.table):
            raise ValueError("Invalid table name")
        if not all((self.access_key, self.secret_key, self.region)):
            raise ValueError("Explicit emulator credentials required")
        if self.access_key.startswith(("AKIA", "ASIA")):
            raise ValueError("AWS credentials forbidden")

    @classmethod
    def from_env(cls):
        if os.getenv("APP_ENV", "local") not in {"local", "ci"}:
            raise ValueError("Only local/ci mode is implemented")
        return cls(
            endpoint=os.getenv("AWS_ENDPOINT_URL", ""),
            queue_url=os.getenv("SQS_QUEUE_URL", ""),
            bucket=os.getenv("EVIDENCE_BUCKET", ""),
            table=os.getenv("EVIDENCE_TABLE", ""),
            access_key=os.getenv("EMULATOR_ACCESS_KEY_ID", ""),
            secret_key=os.getenv("EMULATOR_SECRET_ACCESS_KEY", ""),
            region=os.getenv("AWS_REGION", "us-east-1"),
        )

    def client(self, service):
        return boto3.client(
            service,
            endpoint_url=self.endpoint,
            region_name=self.region,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            config=Config(
                connect_timeout=2,
                read_timeout=25 if service == "sqs" else 5,
                retries={"total_max_attempts": 1},
                proxies={},
                signature_version="v4",
                s3={"addressing_style": "path"},
                ignore_configured_endpoint_urls=True,
            ),
        )
