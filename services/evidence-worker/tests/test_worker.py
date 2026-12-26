import io
import json
import socket
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from evidence_worker.config import Settings
from evidence_worker.event import SCHEMA, InvalidEvent, decode
from evidence_worker.worker import Worker, retry_delay

ACK = {"ResponseMetadata": {"HTTPStatusCode": 200}}


def error(name):
    return ClientError({"Error": {"Code": name}}, "test")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("Unexpected network")

    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket.socket, "connect_ex", denied)


@pytest.fixture
def settings():
    return Settings(
        "http://aws-emulator:4566",
        "http://aws-emulator:4566/000/events",
        "evidence-test",
        "event-index",
        "test",
        "test",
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
        "payload": {"quantity": 2},
    }


def message(event):
    return {
        "Body": json.dumps(event),
        "ReceiptHandle": "receipt",
        "Attributes": {"ApproximateReceiveCount": "2"},
    }


@pytest.fixture
def worker(settings):
    sqs, s3, db = Mock(), Mock(), Mock()
    sqs.delete_message.return_value = ACK
    sqs.change_message_visibility.return_value = ACK
    db.put_item.return_value = ACK
    db.update_item.return_value = ACK
    s3.put_object.return_value = ACK
    return Worker(settings, sqs, s3, db)


def archived(worker, event, state="PENDING"):
    evidence = decode(json.dumps(event))
    worker.db.put_item.side_effect = error("ConditionalCheckFailedException")
    worker.db.get_item.return_value = ACK | {
        "Item": {
            "sha256": {"S": evidence.digest},
            "s3_key": {"S": evidence.key},
            "state": {"S": state},
        }
    }
    worker.s3.put_object.side_effect = error("PreconditionFailed")
    worker.s3.get_object.return_value = ACK | {"Body": io.BytesIO(evidence.body)}
    return evidence


def test_success_order(worker, event):
    evidence = decode(json.dumps(event))
    worker.s3.get_object.return_value = ACK | {"Body": io.BytesIO(evidence.body)}
    calls = Mock()
    calls.attach_mock(worker.db, "db")
    calls.attach_mock(worker.s3, "s3")
    calls.attach_mock(worker.sqs, "sqs")
    assert worker.handle(message(event))
    assert [c[0] for c in calls.mock_calls] == [
        "db.put_item",
        "s3.put_object",
        "s3.get_object",
        "db.update_item",
        "sqs.delete_message",
    ]
    assert worker.s3.put_object.call_args.kwargs["IfNoneMatch"] == "*"
    assert worker.db.put_item.call_args.kwargs["Item"]["state"] == {"S": "PENDING"}


@pytest.mark.parametrize("state", ["PENDING", "COMPLETED"])
def test_duplicate(worker, event, state):
    archived(worker, event, state)
    assert worker.handle(message(event))
    assert worker.db.get_item.call_args.kwargs["ConsistentRead"]
    assert worker.sqs.delete_message.call_count == 1
    if state == "COMPLETED":
        worker.s3.put_object.assert_not_called()
        worker.db.update_item.assert_not_called()
    else:
        worker.db.update_item.assert_called_once()


def test_conflict(worker, event):
    archived(worker, event)
    event["payload"]["quantity"] = 3
    assert not worker.handle(message(event))
    worker.s3.put_object.assert_not_called()
    worker.sqs.delete_message.assert_not_called()


def test_archive_conflict(worker, event):
    archived(worker, event)
    worker.s3.get_object.return_value = ACK | {"Body": io.BytesIO(b"other")}
    assert not worker.handle(message(event))
    worker.db.update_item.assert_not_called()
    worker.sqs.delete_message.assert_not_called()


@pytest.mark.parametrize(
    "service,method",
    [("db", "put_item"), ("s3", "put_object"), ("s3", "get_object"), ("db", "update_item")],
)
def test_partial_failure(worker, event, service, method):
    evidence = decode(json.dumps(event))
    worker.s3.get_object.return_value = ACK | {"Body": io.BytesIO(evidence.body)}
    getattr(getattr(worker, service), method).side_effect = error("InternalError")
    assert not worker.handle(message(event))
    worker.sqs.delete_message.assert_not_called()
    assert worker.sqs.change_message_visibility.call_args.kwargs["VisibilityTimeout"] == 10


def test_ack_failure(worker, event):
    archived(worker, event, "COMPLETED")
    worker.sqs.delete_message.side_effect = error("InternalError")
    assert not worker.handle(message(event))
    worker.sqs.change_message_visibility.assert_called_once()


def test_missing_archive(worker, event):
    archived(worker, event, "COMPLETED")
    worker.s3.get_object.side_effect = error("NoSuchKey")
    assert not worker.handle(message(event))
    worker.sqs.delete_message.assert_not_called()
    worker.s3.put_object.assert_not_called()


def test_missing_ack(worker, event):
    worker.db.put_item.return_value = {}
    assert not worker.handle(message(event))
    worker.sqs.delete_message.assert_not_called()


def test_invalid_message(worker, event):
    event["timestamp"] = "2026-02-30T00:00:00Z"
    assert not worker.handle(message(event))
    worker.db.put_item.assert_not_called()
    worker.sqs.delete_message.assert_not_called()


def test_poll(worker):
    worker.sqs.receive_message.return_value = ACK
    worker.poll_once()
    args = worker.sqs.receive_message.call_args.kwargs
    assert args["WaitTimeSeconds"] == 20
    assert args["VisibilityTimeout"] == 120
    assert args["MaxNumberOfMessages"] == 1


def test_backoff():
    assert [retry_delay(x) for x in (1, 2, 3, 100)] == [5, 10, 20, 900]


def test_contract(event):
    path = Path(__file__).resolve().parents[3] / "contracts/event-v1.schema.json"
    assert SCHEMA == json.loads(path.read_text())
    a = decode(json.dumps(event))
    b = decode(json.dumps(dict(reversed(list(event.items())))))
    assert a == b
    assert len(a.digest) == 64
    assert a.key.startswith("evidence/v1/")
    event["source"] = "bot-2"
    assert decode(json.dumps(event)).key != a.key


@pytest.mark.parametrize("body", ['{"x":1,"x":2}', "{", "[]", "x" * 131073])
def test_bad_body(body):
    with pytest.raises(InvalidEvent):
        decode(body)


@pytest.mark.parametrize(
    "endpoint",
    [
        "",
        "https://sqs.us-east-1.amazonaws.com:443",
        "http://evil.test:4566",
        "http://aws-emulator:4566?x=1",
    ],
)
def test_endpoint(settings, endpoint):
    with pytest.raises(ValueError):
        replace(settings, endpoint=endpoint)


def test_credentials(settings, monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "ambient")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "ambient-token")
    for service in ("sqs", "s3", "dynamodb"):
        client = settings.client(service)
        try:
            assert client.meta.endpoint_url == settings.endpoint
            assert client._request_signer._credentials.access_key == "test"
            assert client._request_signer._credentials.token is None
        finally:
            client.close()
