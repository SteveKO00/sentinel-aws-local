import re
import time
from collections import deque
from contextlib import asynccontextmanager
from threading import Lock
from typing import Any, Literal

import boto3
import jwt
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from .config import Settings
from .event import ID_PATTERN, MAX_BYTES, Event, parse_event


class Accepted(BaseModel):
    event_id: str
    status: Literal["accepted"]


class Error(BaseModel):
    detail: str


class RateLimiter:
    def __init__(self, limit: int = 60, capacity: int = 10_000, clock=time.monotonic):
        self.limit, self.capacity, self.clock = limit, capacity, clock
        self.entries: dict[str, deque[float]] = {}
        self.lock = Lock()

    def allow(self, client: str) -> bool:
        with self.lock:
            now = self.clock()
            cutoff = now - 60
            if client not in self.entries and len(self.entries) >= self.capacity:
                for key in list(self.entries):
                    if self.entries[key][-1] <= cutoff:
                        del self.entries[key]
                if len(self.entries) >= self.capacity:
                    return False
            hits = self.entries.setdefault(client, deque())
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


def identity(request: Request, settings: Settings) -> str:
    auth = request.headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    try:
        if scheme.lower() != "bearer" or not token or len(token) > 8192:
            raise jwt.InvalidTokenError()
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer=settings.issuer,
            audience=settings.audience,
            options={"require": ["exp", "iss", "aud", "sub"], "strict_aud": True},
        )
        if any(type(claims[key]) is not int for key in ("exp", "iat", "nbf") if key in claims):
            raise jwt.InvalidTokenError()
        subject = claims["sub"]
        if not isinstance(subject, str) or not re.fullmatch(ID_PATTERN, subject):
            raise jwt.InvalidTokenError()
        return subject
    except (jwt.PyJWTError, ValueError, TypeError, OverflowError, RecursionError):
        raise HTTPException(
            401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"}
        ) from None


def sqs_client(settings: Settings) -> Any:
    return boto3.client(
        "sqs",
        endpoint_url=settings.endpoint,
        region_name=settings.region,
        aws_access_key_id=settings.access_key,
        aws_secret_access_key=settings.secret_key,
        aws_session_token=None,
        config=Config(
            connect_timeout=2,
            read_timeout=5,
            retries={"total_max_attempts": 1},
            proxies={},
            signature_version="v4",
        ),
    )


def publish(client: Any, queue_url: str, message: str) -> None:
    try:
        response = client.send_message(QueueUrl=queue_url, MessageBody=message)
    except (BotoCoreError, ClientError):
        raise HTTPException(503, "Event queue unavailable") from None
    if response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 200 or not response.get(
        "MessageId"
    ):
        raise HTTPException(503, "Event queue did not acknowledge")


async def bounded_body(request: Request) -> bytes:
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BYTES:
                raise HTTPException(413, "Event too large")
            body.extend(chunk)
    except ClientDisconnect:
        raise HTTPException(400, "Incomplete request") from None
    return bytes(body)


RESPONSES = {
    400: {"description": "Incomplete request", "model": Error},
    401: {
        "description": "Invalid credentials",
        "model": Error,
        "headers": {"WWW-Authenticate": {"schema": {"type": "string"}}},
    },
    403: {"description": "Source mismatch", "model": Error},
    413: {"description": "Event too large", "model": Error},
    415: {"description": "Unsupported media type", "model": Error},
    422: {"description": "Invalid event", "model": Error},
    429: {
        "description": "Rate limit exceeded",
        "model": Error,
        "headers": {"Retry-After": {"schema": {"type": "integer"}}},
    },
    503: {"description": "Queue unavailable", "model": Error},
}


def create_app(settings: Settings | None = None, client: Any = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings if settings is not None else Settings.from_env()
        app.state.client = client if client is not None else sqs_client(app.state.settings)
        app.state.limiter = RateLimiter()
        try:
            yield
        finally:
            if client is None:
                app.state.client.close()

    app = FastAPI(title="Ingestion API", version="1.0.0", lifespan=lifespan)

    @app.post(
        "/v1/events",
        status_code=202,
        response_model=Accepted,
        responses=RESPONSES,
        openapi_extra={
            "security": [{"HTTPBearer": []}],
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": Event.model_json_schema()}},
            },
        },
    )
    async def ingest(request: Request) -> Accepted:
        config = request.app.state.settings
        subject = identity(request, config)
        if not request.app.state.limiter.allow(subject):
            raise HTTPException(429, "Rate limit exceeded", headers={"Retry-After": "60"})
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type != "application/json":
            raise HTTPException(415, "Expected application/json")
        body = await bounded_body(request)
        try:
            event = parse_event(body)
            message = event.message()
        except (ValueError, RecursionError, OverflowError):
            raise HTTPException(422, "Invalid event") from None
        if event.source != subject:
            raise HTTPException(403, "Source mismatch")
        if len(message.encode("utf-8")) > MAX_BYTES:
            raise HTTPException(413, "Event too large")
        await run_in_threadpool(publish, request.app.state.client, config.queue_url, message)
        return Accepted(event_id=event.event_id, status="accepted")

    default_openapi = app.openapi

    def openapi():
        schema = default_openapi()
        schema.setdefault("components", {}).setdefault("securitySchemes", {})["HTTPBearer"] = {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
        }
        return schema

    app.openapi = openapi
    return app
