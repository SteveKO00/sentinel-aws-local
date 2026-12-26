import hashlib
import logging

from botocore.exceptions import BotoCoreError, ClientError

from .event import MAX_BYTES, Evidence, InvalidEvent, decode

LOG = logging.getLogger(__name__)
VISIBILITY = 120


class Conflict(Exception):
    pass


def code(error):
    return error.response.get("Error", {}).get("Code")


def checked(response):
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    if type(status) is not int or not 200 <= status < 300:
        raise RuntimeError("Missing service acknowledgement")
    return response


def retry_delay(attempt):
    return min(900, 5 * 2 ** min(8, max(0, attempt - 1)))


class Worker:
    def __init__(self, settings, sqs, s3, db):
        self.settings = settings
        self.sqs = sqs
        self.s3 = s3
        self.db = db

    def index_key(self, event: Evidence):
        return {"source": {"S": event.source}, "event_id": {"S": event.event_id}}

    def reserve(self, event: Evidence):
        key = self.index_key(event)
        item = key | {
            "sha256": {"S": event.digest},
            "s3_key": {"S": event.key},
            "state": {"S": "PENDING"},
        }
        try:
            checked(
                self.db.put_item(
                    TableName=self.settings.table,
                    Item=item,
                    ConditionExpression="attribute_not_exists(#s) AND attribute_not_exists(event_id)",
                    ExpressionAttributeNames={"#s": "source"},
                )
            )
            return "PENDING"
        except ClientError as error:
            if code(error) != "ConditionalCheckFailedException":
                raise
        existing = checked(
            self.db.get_item(TableName=self.settings.table, Key=key, ConsistentRead=True)
        ).get("Item", {})
        if not existing:
            raise RuntimeError("Reservation not visible")
        if existing.get("sha256") != item["sha256"] or existing.get("s3_key") != item["s3_key"]:
            raise Conflict("Identity conflict")
        state = existing.get("state", {}).get("S")
        if state not in {"PENDING", "COMPLETED"}:
            raise Conflict("Invalid index state")
        return state

    def verify_archive(self, event: Evidence):
        response = checked(self.s3.get_object(Bucket=self.settings.bucket, Key=event.key))
        stream = response["Body"]
        try:
            data = stream.read(MAX_BYTES + 1)
            if data != event.body or hashlib.sha256(data).hexdigest() != event.digest:
                raise Conflict("Archive content conflict")
        finally:
            stream.close()

    def archive(self, event: Evidence):
        try:
            checked(
                self.s3.put_object(
                    Bucket=self.settings.bucket,
                    Key=event.key,
                    Body=event.body,
                    ContentType="application/json",
                    IfNoneMatch="*",
                    Metadata={"sha256": event.digest},
                )
            )
        except ClientError as error:
            if code(error) not in {"PreconditionFailed", "412"}:
                raise
        self.verify_archive(event)

    def complete(self, event: Evidence):
        checked(
            self.db.update_item(
                TableName=self.settings.table,
                Key=self.index_key(event),
                UpdateExpression="SET #st = :completed",
                ConditionExpression=(
                    "sha256 = :digest AND s3_key = :key AND (#st = :pending OR #st = :completed)"
                ),
                ExpressionAttributeNames={"#st": "state"},
                ExpressionAttributeValues={
                    ":digest": {"S": event.digest},
                    ":key": {"S": event.key},
                    ":pending": {"S": "PENDING"},
                    ":completed": {"S": "COMPLETED"},
                },
            )
        )

    def persist(self, event: Evidence):
        state = self.reserve(event)
        if state == "COMPLETED":
            self.verify_archive(event)
        else:
            self.archive(event)
            self.complete(event)

    def handle(self, message):
        receipt = message["ReceiptHandle"]
        try:
            event = decode(message["Body"])
            self.persist(event)
            checked(
                self.sqs.delete_message(QueueUrl=self.settings.queue_url, ReceiptHandle=receipt)
            )
            return True
        except (InvalidEvent, Conflict, ClientError, BotoCoreError, RuntimeError, OSError):
            # Never log payloads, receipt handles, exception strings or credentials.
            LOG.warning("Message not acknowledged; retry/redrive")
            try:
                attempt = int(message.get("Attributes", {}).get("ApproximateReceiveCount", "1"))
                checked(
                    self.sqs.change_message_visibility(
                        QueueUrl=self.settings.queue_url,
                        ReceiptHandle=receipt,
                        VisibilityTimeout=retry_delay(attempt),
                    )
                )
            except (ClientError, BotoCoreError, RuntimeError, ValueError):
                LOG.warning("Visibility update failed; original timeout remains")
            return False

    def poll_once(self):
        response = checked(
            self.sqs.receive_message(
                QueueUrl=self.settings.queue_url,
                MaxNumberOfMessages=1,
                WaitTimeSeconds=20,
                VisibilityTimeout=VISIBILITY,
                MessageSystemAttributeNames=["ApproximateReceiveCount"],
            )
        )
        for message in response.get("Messages", []):
            self.handle(message)

    def run(self, stop):
        failures = 0
        while not stop.is_set():
            try:
                self.poll_once()
                failures = 0
            except (ClientError, BotoCoreError, RuntimeError, OSError):
                failures += 1
                LOG.warning("Queue poll failed")
                stop.wait(retry_delay(failures))
            if not stop.is_set():
                stop.wait(0.1)
