import hashlib
import json
from dataclasses import dataclass
from importlib.resources import files

from jsonschema import Draft202012Validator, FormatChecker

MAX_BYTES = 128 * 1024
SCHEMA = json.loads(files("evidence_worker").joinpath("event-v1.schema.json").read_text())
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())


class InvalidEvent(ValueError):
    pass


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidEvent("Duplicate JSON key")
        result[key] = value
    return result


def canonical(value):
    return json.dumps(
        value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode("ascii")


@dataclass(frozen=True)
class Evidence:
    source: str
    event_id: str
    body: bytes
    digest: str
    key: str


def decode(body: str) -> Evidence:
    try:
        if len(body.encode("utf-8")) > MAX_BYTES:
            raise InvalidEvent("Oversized event")
        value = json.loads(body, object_pairs_hook=unique_object)
        if not VALIDATOR.is_valid(value):
            raise InvalidEvent("Schema violation")
        data = canonical(value)
        if len(data) > MAX_BYTES:
            raise InvalidEvent("Oversized canonical event")
        identity = hashlib.sha256(canonical([value["source"], value["event_id"]])).hexdigest()
        return Evidence(
            value["source"],
            value["event_id"],
            data,
            hashlib.sha256(data).hexdigest(),
            f"evidence/v1/{identity}.json",
        )
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise InvalidEvent("Invalid event") from None
