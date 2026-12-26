import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "aws-emulator"})


def origin(url: str) -> tuple[str, str, int]:
    try:
        parts = urlsplit(url)
        if (
            any(ord(c) <= 32 or ord(c) == 127 or c.isspace() for c in url)
            or any(c in url for c in "?#\\")
            or parts.scheme not in {"http", "https"}
            or parts.hostname not in LOCAL_HOSTS
            or parts.username is not None
            or parts.password is not None
            or parts.port is None
            or parts.port == 0
        ):
            raise ValueError
        return parts.scheme, parts.hostname, parts.port
    except ValueError:
        raise ValueError("Explicit local emulator URL with port required") from None


@dataclass(frozen=True)
class Settings:
    endpoint: str
    queue_url: str
    issuer: str
    audience: str
    jwt_secret: str = field(repr=False)
    access_key: str = field(repr=False)
    secret_key: str = field(repr=False)
    region: str = "us-east-1"

    def __post_init__(self) -> None:
        if (
            origin(self.endpoint) != origin(self.queue_url)
            or urlsplit(self.endpoint).path not in {"", "/"}
            or not re.fullmatch(
                r"/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+", urlsplit(self.queue_url).path
            )
        ):
            raise ValueError("Queue URL must use the configured emulator origin")
        if len(self.jwt_secret.encode()) < 32 or not all(
            (self.issuer, self.audience, self.access_key, self.secret_key, self.region)
        ):
            raise ValueError("JWT configuration and explicit emulator credentials required")
        if self.access_key.startswith(("AKIA", "ASIA")):
            raise ValueError("Do not use AWS credentials for local ingestion")

    @classmethod
    def from_env(cls) -> "Settings":
        if os.getenv("APP_ENV", "local") not in {"local", "ci"}:
            raise ValueError("Only local/ci mode is implemented")
        return cls(
            endpoint=os.getenv("AWS_ENDPOINT_URL", ""),
            queue_url=os.getenv("SQS_QUEUE_URL", ""),
            issuer=os.getenv("JWT_ISSUER", ""),
            audience=os.getenv("JWT_AUDIENCE", ""),
            jwt_secret=os.getenv("JWT_SECRET", ""),
            access_key=os.getenv("EMULATOR_ACCESS_KEY_ID", ""),
            secret_key=os.getenv("EMULATOR_SECRET_ACCESS_KEY", ""),
            region=os.getenv("AWS_REGION", "us-east-1"),
        )
