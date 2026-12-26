import json
import socket
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import jwt
import pytest
import yaml
from botocore.exceptions import EndpointConnectionError
from botocore.stub import Stubber
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

from ingestion_api.config import Settings, origin
from ingestion_api.event import MAX_BYTES, Event
from ingestion_api.main import RateLimiter, create_app, sqs_client


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("Unit tests must not open outbound sockets")

    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket.socket, "connect_ex", denied)


@pytest.fixture
def settings():
    return Settings(
        endpoint="http://aws-emulator:4566",
        queue_url="http://aws-emulator:4566/000/events",
        issuer="local-issuer",
        audience="local-ingestion",
        jwt_secret="x" * 32,
        access_key="test",
        secret_key="test",
    )


@pytest.fixture
def event():
    return {
        "event_id": "event-1",
        "source": "bot-1",
        "event_type": "execution.report",
        "timestamp": "2026-12-26T01:00:00Z",
        "trace_id": "trace-1",
        "schema_version": "1",
        "payload": {"price": 123.45, "quantity": 2},
    }


def token(settings, **changes):
    claims = {
        "iss": settings.issuer,
        "aud": settings.audience,
        "sub": "bot-1",
        "exp": int(time.time()) + 120,
    }
    claims.update(changes)
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


def headers(settings, **changes):
    return {"Authorization": "Bearer " + token(settings, **changes)}


@pytest.fixture
def queue():
    return Mock(
        send_message=Mock(
            return_value={"MessageId": "m-1", "ResponseMetadata": {"HTTPStatusCode": 200}}
        )
    )


@pytest.fixture
def api(settings, queue):
    with TestClient(create_app(settings, queue)) as client:
        yield client


def test_accept(api, settings, event, queue):
    response = api.post("/v1/events", json=event, headers=headers(settings))
    assert response.status_code == 202
    assert response.json() == {"event_id": "event-1", "status": "accepted"}
    queue.send_message.assert_called_once_with(
        QueueUrl=settings.queue_url, MessageBody=Event.model_validate(event).message()
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"exp": 1},
        {"iss": "wrong"},
        {"aud": "wrong"},
        {"aud": ["local-ingestion"]},
        {"sub": "bad subject"},
        {"exp": float("inf")},
        {"exp": "9999999999"},
        {"nbf": 9999999999},
    ],
)
def test_invalid_claims(api, settings, event, queue, changes):
    response = api.post("/v1/events", json=event, headers=headers(settings, **changes))
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    queue.send_message.assert_not_called()


def test_missing_and_invalid_signature(api, settings, event, queue):
    assert api.post("/v1/events", json=event).status_code == 401
    wrong = headers(replace(settings, jwt_secret="y" * 32))
    assert api.post("/v1/events", json=event, headers=wrong).status_code == 401
    claims = {"iss": settings.issuer, "aud": settings.audience, "sub": "bot-1"}
    missing = jwt.encode(claims, settings.jwt_secret, algorithm="HS256")
    unsigned = jwt.encode(claims | {"exp": int(time.time()) + 120}, "", algorithm="none")
    for invalid in (missing, unsigned, "not-a-jwt"):
        response = api.post(
            "/v1/events", json=event, headers={"Authorization": f"Bearer {invalid}"}
        )
        assert response.status_code == 401
    queue.send_message.assert_not_called()


def test_source_binding(api, settings, event, queue):
    response = api.post("/v1/events", json=event, headers=headers(settings, sub="other"))
    assert response.status_code == 403
    queue.send_message.assert_not_called()


@pytest.mark.parametrize(
    "changes",
    [
        {"schema_version": 1},
        {"schema_version": "2"},
        {"timestamp": "2026-02-30T00:00:00Z"},
        {"timestamp": "2026-12-26T00:00:00"},
        {"timestamp": "2026-12-26T00:00:00+00:99"},
        {"extra": 1},
        {"payload": []},
        {"event_id": ""},
    ],
)
def test_invalid_events(api, settings, event, queue, changes):
    response = api.post("/v1/events", json=event | changes, headers=headers(settings))
    assert response.status_code == 422
    queue.send_message.assert_not_called()


@pytest.mark.parametrize("body", [b'{"source":"a","source":"b"}', b"{", b"\xff"])
def test_invalid_json(api, settings, queue, body):
    response = api.post(
        "/v1/events", content=body, headers=headers(settings) | {"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    queue.send_message.assert_not_called()


def test_nonfinite(api, settings, event, queue):
    event["payload"] = {"bad": float("nan")}
    response = api.post(
        "/v1/events",
        content=json.dumps(event),
        headers=headers(settings) | {"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    queue.send_message.assert_not_called()


def test_size_and_media_type(api, settings, event, queue):
    assert api.post("/v1/events", content=b"a", headers=headers(settings)).status_code == 415
    response = api.post(
        "/v1/events",
        content=b"a" * (MAX_BYTES + 1),
        headers=headers(settings) | {"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    event["payload"] = {"text": "é" * 25000}
    assert api.post("/v1/events", json=event, headers=headers(settings)).status_code == 413
    queue.send_message.assert_not_called()


def test_rate_limit(api, settings, event, queue):
    for _ in range(60):
        assert api.post("/v1/events", json=event, headers=headers(settings)).status_code == 202
    response = api.post("/v1/events", json=event, headers=headers(settings))
    assert response.status_code == 429 and response.headers["Retry-After"] == "60"
    assert queue.send_message.call_count == 60
    response = api.post(
        "/v1/events", json=event | {"source": "bot-2"}, headers=headers(settings, sub="bot-2")
    )
    assert response.status_code == 202


def test_limiter_expiry_and_capacity():
    now = [0.0]
    limiter = RateLimiter(limit=1, capacity=1, clock=lambda: now[0])
    assert limiter.allow("one") and not limiter.allow("one") and not limiter.allow("two")
    now[0] = 60.0
    assert limiter.allow("two")


def test_queue_error_and_missing_ack(api, settings, event, queue):
    queue.send_message.side_effect = EndpointConnectionError(endpoint_url=settings.endpoint)
    assert api.post("/v1/events", json=event, headers=headers(settings)).status_code == 503
    queue.send_message.side_effect = None
    queue.send_message.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}
    assert api.post("/v1/events", json=event, headers=headers(settings)).status_code == 503


@pytest.mark.parametrize(
    "endpoint",
    [
        "",
        "https://sqs.us-east-1.amazonaws.com:443",
        "http://evil.test:4566",
        "http://aws-emulator:4566@evil.test:80",
        "http://aws-emulator:4566/path",
        "http://aws-emulator",
        "http://aws-emulator:4566?x=1",
        "http://aws-emulator:4566#",
        "\x00http://aws-emulator:4566",
    ],
)
def test_fail_closed(settings, endpoint):
    with pytest.raises(ValueError):
        replace(settings, endpoint=endpoint)


def test_wrong_queue_and_credentials(settings):
    with pytest.raises(ValueError):
        replace(settings, queue_url="http://localhost:4566/000/events")
    with pytest.raises(ValueError):
        replace(settings, queue_url=settings.endpoint + "/../events")
    with pytest.raises(ValueError):
        replace(settings, access_key="AKIAEXAMPLE")
    with pytest.raises(ValueError):
        replace(settings, jwt_secret="short")


def test_missing_endpoint_startup(monkeypatch):
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    with pytest.raises(ValueError), TestClient(create_app()):
        pass


def test_production_mode_refused(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValueError, match="local/ci"):
        Settings.from_env()


def test_sdk_explicit_credentials(settings, monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "ambient")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "ambient-token")
    client = sqs_client(settings)
    try:
        assert client.meta.endpoint_url == settings.endpoint
        assert client._request_signer._credentials.access_key == settings.access_key
        assert client._request_signer._credentials.token is None
        assert client.meta.config.proxies == {}
    finally:
        client.close()


def test_sdk_stubber(settings, event):
    client = sqs_client(settings)
    expected = {
        "QueueUrl": settings.queue_url,
        "MessageBody": Event.model_validate(event).message(),
    }
    try:
        with Stubber(client) as stub:
            stub.add_response(
                "send_message",
                {"MessageId": "m-1", "ResponseMetadata": {"HTTPStatusCode": 200}},
                expected,
            )
            stub.add_client_error(
                "send_message", "AccessDenied", http_status_code=403, expected_params=expected
            )
            with TestClient(create_app(settings, client)) as api:
                accepted = api.post("/v1/events", json=event, headers=headers(settings))
                denied = api.post("/v1/events", json=event, headers=headers(settings))
                assert accepted.status_code == 202
                assert denied.status_code == 503
            stub.assert_no_pending_responses()
    finally:
        client.close()


def test_sdk_wire_target(settings, event):
    client = sqs_client(settings)
    targets = []

    def intercept(request, **kwargs):
        targets.append(request.url)
        assert origin(request.url) == origin(settings.endpoint)
        assert request.headers["Authorization"].startswith(b"AWS4-HMAC-SHA256")
        raise EndpointConnectionError(endpoint_url=request.url)

    client.meta.events.register("before-send.sqs.SendMessage", intercept)
    try:
        with TestClient(create_app(settings, client)) as api:
            response = api.post("/v1/events", json=event, headers=headers(settings))
            assert response.status_code == 503
        assert len(targets) == 1
    finally:
        client.close()


def test_contract_matches(event):
    root = Path(__file__).resolve().parents[3] / "contracts"
    schema = json.loads((root / "event-v1.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    validator.validate(event)
    assert not validator.is_valid(event | {"timestamp": "2026-02-30T00:00:00Z"})
    assert not validator.is_valid(event | {"schema_version": 2})
    assert {k: v for k, v in schema.items() if k != "$schema"} == Event.model_json_schema()
    contract = (root / "openapi.yaml").read_text()
    assert json.loads(contract) == yaml.safe_load(contract) == create_app().openapi()
