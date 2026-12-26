import json
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

MAX_BYTES = 128 * 1024
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$"
TIME_PATTERN = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"(\.[0-9]{1,6})?(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])$"
)
Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN, max_length=128)]
Timestamp = Annotated[str, StringConstraints(pattern=TIME_PATTERN, max_length=32)]


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    event_id: Identifier
    source: Identifier
    event_type: Identifier
    timestamp: Timestamp = Field(json_schema_extra={"format": "date-time"})
    trace_id: Identifier
    schema_version: Literal["1"]
    payload: dict[str, Any]

    @field_validator("timestamp")
    @classmethod
    def valid_timestamp(cls, value: str) -> str:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return value

    def message(self) -> str:
        return json.dumps(
            self.model_dump(),
            ensure_ascii=True,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def parse_event(body: bytes) -> Event:
    return Event.model_validate(json.loads(body.decode("utf-8"), object_pairs_hook=unique_object))
