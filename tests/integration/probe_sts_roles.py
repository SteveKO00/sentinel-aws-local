"""Isolated STS compatibility probe; never supplies credentials to applications."""
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

import boto3
from botocore.config import Config
from botocore.credentials import RefreshableCredentials
from botocore.exceptions import BotoCoreError, ClientError
from botocore.session import Session

from bootstrap import ENDPOINT, client

ACCOUNT = "000000000000"
CA = "/runtime/ca.pem"
CONFIG = Config(proxies={}, retries={"total_max_attempts": 1},
                connect_timeout=3, read_timeout=5)
DENIED = {"AccessDenied", "AccessDeniedException", "InvalidClientTokenId",
          "InvalidToken", "UnrecognizedClientException", "ExpiredToken",
          "ExpiredTokenException", "InvalidSecurityToken", "SignatureDoesNotMatch"}


def error(exc):
    if isinstance(exc, ClientError):
        code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
        return {"status": "api_error", "code": code if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) else "Unknown"}
    return {"status": "client_error", "type": type(exc).__name__}


def scoped(service, credentials, token=True):
    return boto3.client(
        service, endpoint_url=ENDPOINT, region_name="us-east-1",
        verify=CA, config=CONFIG,
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials.get("SessionToken") if token else None,
    )


def negative(call):
    try:
        call()
    except (ClientError, BotoCoreError) as exc:
        outcome = error(exc)
        if outcome.get("code") in DENIED:
            outcome["status"] = "rejected"
        return outcome
    return {"status": "unexpected_success"}


def identity(sts, role, session):
    result = sts.get_caller_identity()
    return (result["Account"] == ACCOUNT and
            result["Arn"] == f"arn:aws:sts::{ACCOUNT}:assumed-role/{role}/{session}")


def session_data(response):
    c = response["Credentials"]
    if not all(isinstance(c.get(k), str) and c[k] for k in
               ("AccessKeyId", "SecretAccessKey", "SessionToken")):
        raise RuntimeError("Incomplete temporary credentials")
    expiry = c["Expiration"]
    if not isinstance(expiry, datetime) or expiry.tzinfo is None:
        raise RuntimeError("Invalid expiration metadata")
    if not 0 < (expiry - datetime.now(timezone.utc)).total_seconds() <= 3700:
        raise RuntimeError("Unexpected session lifetime")
    return c


def verified(results):
    expected = {
        "CreateDisposableQueue": "configuration_verified",
        "CreateIdentities": "configuration_verified",
        "CreateIssuerKeys": "api_success",
        "IssuerIdentity": "identity_verified",
        "RolePermissions": "configuration_verified",
        "RoleQueueRoundtrip": "roundtrip_verified",
        "ApiReceiveDenied": "rejected",
        "WorkerSendDenied": "rejected",
    }
    scoped_status = {
        "AssumeRole": "temporary_credentials_verified",
        "SessionIdentity": "identity_verified",
        "MissingToken": "rejected",
        "WrongToken": "rejected",
        "CrossRole": "rejected",
        "Reissue": "new_session_verified",
        "SDKRefresh": "sdk_refresh_verified",
        "SDKRefreshFailure": "sdk_fail_closed_verified",
        "ServerExpiration": "rejected",
        "PostExpiryReissue": "new_session_verified",
    }
    for kind in ("api", "worker"):
        expected.update({f"{key}_{kind}": status for key, status in scoped_status.items()})
    if {name: value.get("status") for name, value in results.items()} != expected:
        return False
    # Invalid signatures or missing credentials cannot prove authorization.
    return all(results[name].get("code") in {"AccessDenied", "AccessDeniedException"}
               for name in ("CrossRole_api", "CrossRole_worker", "ApiReceiveDenied", "WorkerSendDenied"))


def main():
    if os.environ.get("SENTINEL_DISPOSABLE_CI") != "1":
        raise RuntimeError("Disposable CI required")
    if os.environ.get("AWS_CA_BUNDLE") != CA or ENDPOINT != "https://127.0.0.1:9297":
        raise RuntimeError("Local TLS endpoint required")
    if client("sts").get_caller_identity()["Account"] != ACCOUNT:
        raise RuntimeError("Non-local account")
    iam = client("iam")
    suffix = secrets.token_hex(6)
    names = {kind: "sentinel-probe-" + kind + "-" + suffix for kind in ("api", "worker")}
    arns = {k: f"arn:aws:iam::{ACCOUNT}:role/{v}" for k, v in names.items()}
    users = {k: v + "-issuer" for k, v in names.items()}
    results = {}
    stage = "CreateDisposableQueue"
    try:
        queue_name = "sentinel-probe-sts-" + suffix
        queue = client("sqs").create_queue(QueueName=queue_name, Attributes={"SqsManagedSseEnabled": "true"})["QueueUrl"]
        from urllib.parse import urlsplit
        parts = urlsplit(queue)
        if (parts.scheme, parts.hostname, parts.port) != ("https", "127.0.0.1", 9297) or parts.username or parts.password or parts.query or parts.fragment:
            raise RuntimeError("Unexpected queue endpoint")
        queue_arn = f"arn:aws:sqs:us-east-1:{ACCOUNT}:{queue_name}"
        if client("sqs").get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"] != queue_arn:
            raise RuntimeError("Unexpected queue ARN")
        results[stage] = {"status": "configuration_verified"}
        stage = "CreateIdentities"
        # Separate narrowly scoped issuers, no provisioner credentials in scoped clients.
        for k in names:
            iam.create_user(UserName=users[k])
            trust = {"Version": "2012-10-17", "Statement": [{
                "Effect": "Allow", "Principal": {"AWS": f"arn:aws:iam::{ACCOUNT}:user/{users[k]}"},
                "Action": "sts:AssumeRole"}]}
            iam.create_role(RoleName=names[k], AssumeRolePolicyDocument=json.dumps(trust))
            if iam.get_role(RoleName=names[k])["Role"]["AssumeRolePolicyDocument"] != trust:
                raise RuntimeError("Trust policy mismatch")
            grant = {"Version": "2012-10-17", "Statement": [{
                "Effect": "Allow", "Action": "sts:AssumeRole", "Resource": arns[k]}]}
            iam.put_user_policy(UserName=users[k], PolicyName="probe-assume-only",
                                PolicyDocument=json.dumps(grant))
            if iam.get_user_policy(UserName=users[k], PolicyName="probe-assume-only")["PolicyDocument"] != grant:
                raise RuntimeError("Issuer policy mismatch")
        results[stage] = {"status": "configuration_verified"}
        stage = "RolePermissions"
        for k in names:
            actions = ["sqs:SendMessage"] if k == "api" else ["sqs:ReceiveMessage", "sqs:DeleteMessage"]
            policy = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": actions, "Resource": queue_arn}]}
            iam.put_role_policy(RoleName=names[k], PolicyName="probe-queue-only", PolicyDocument=json.dumps(policy))
            if iam.get_role_policy(RoleName=names[k], PolicyName="probe-queue-only")["PolicyDocument"] != policy:
                raise RuntimeError("Role permissions mismatch")
        results[stage] = {"status": "configuration_verified"}
        stage = "CreateIssuerKeys"
        sources = {k: iam.create_access_key(UserName=users[k])["AccessKey"] for k in names}
        issuers = {k: scoped("sts", key) for k, key in sources.items()}
        results[stage] = {"status": "api_success"}
        stage = "IssuerIdentity"
        for k, sts in issuers.items():
            info = sts.get_caller_identity()
            if info["Account"] != ACCOUNT or info["Arn"] != f"arn:aws:iam::{ACCOUNT}:user/{users[k]}":
                raise RuntimeError("Issuer identity mismatch")
        results[stage] = {"status": "identity_verified"}
        sessions = {}
        def assume(k, session):
            response = issuers[k].assume_role(RoleArn=arns[k], RoleSessionName=session,
                                             DurationSeconds=900)
            return session_data(response)

        for k in names:
            stage = "AssumeRole_" + k
            sessions[k] = assume(k, "initial")
            results[stage] = {"status": "temporary_credentials_verified"}
            stage = "SessionIdentity_" + k
            if not identity(scoped("sts", sessions[k]), names[k], "initial"):
                raise RuntimeError("Assumed identity mismatch")
            results[stage] = {"status": "identity_verified"}
            results["MissingToken_" + k] = negative(
                lambda: scoped("sts", sessions[k], token=False).get_caller_identity())
            tampered = dict(sessions[k], SessionToken=secrets.token_hex(32))
            results["WrongToken_" + k] = negative(
                lambda: scoped("sts", tampered).get_caller_identity())
        for k, other in (("api", "worker"), ("worker", "api")):
            results["CrossRole_" + k] = negative(
                lambda: issuers[k].assume_role(RoleArn=arns[other], RoleSessionName="wrong-role",
                                               DurationSeconds=900))
        # Reissue using only the scoped issuer, not the provisioner.
        for k in names:
            stage = "Reissue_" + k
            fresh = assume(k, "renewed")
            if fresh["AccessKeyId"] == sessions[k]["AccessKeyId"] or not identity(
                    scoped("sts", fresh), names[k], "renewed"):
                raise RuntimeError("Reissued session identity mismatch")
            results[stage] = {"status": "new_session_verified"}

        # Verify actual data-plane calls with role sessions, never provisioner.
        stage = "RoleQueueRoundtrip"
        api = scoped("sqs", sessions["api"])
        worker = scoped("sqs", sessions["worker"])
        body = secrets.token_hex(16)
        api.send_message(QueueUrl=queue, MessageBody=body)
        results["ApiReceiveDenied"] = negative(lambda: api.receive_message(QueueUrl=queue, WaitTimeSeconds=0))
        results["WorkerSendDenied"] = negative(lambda: worker.send_message(QueueUrl=queue, MessageBody="negative-probe"))
        messages = worker.receive_message(QueueUrl=queue, WaitTimeSeconds=5).get("Messages", [])
        if len(messages) != 1 or messages[0]["Body"] != body:
            raise RuntimeError("Role queue roundtrip mismatch")
        worker.delete_message(QueueUrl=queue, ReceiptHandle=messages[0]["ReceiptHandle"])
        results[stage] = {"status": "roundtrip_verified"}

        def metadata(c, expiry):
            return {"access_key": c["AccessKeyId"], "secret_key": c["SecretAccessKey"],
                    "token": c["SessionToken"], "expiry_time": expiry.isoformat()}

        # Both role providers refresh independently. Short SDK cache lifetime
        # is distinct from the unmodified server-side token expiration.
        for k in names:
            stage = "SDKRefresh_" + k
            initial = sessions[k]
            calls = []
            def refresh():
                c = assume(k, "sdk-refresh")
                calls.append(1)
                return metadata(c, c["Expiration"])
            credentials = RefreshableCredentials.create_from_metadata(
                metadata(initial, datetime.now(timezone.utc) + timedelta(seconds=1)),
                refresh_using=refresh, method="sentinel-disposable",
                advisory_timeout=5, mandatory_timeout=5)
            sdk = Session()
            sdk._credentials = credentials
            sts = sdk.create_client("sts", endpoint_url=ENDPOINT, region_name="us-east-1",
                                    verify=CA, config=CONFIG)
            if not identity(sts, names[k], "sdk-refresh") or not calls:
                raise RuntimeError("SDK refresh identity mismatch")
            results[stage] = {"status": "sdk_refresh_verified"}

            stage = "SDKRefreshFailure_" + k
            def fail_refresh():
                raise RuntimeError("Intentional unavailable issuer")
            failed = RefreshableCredentials.create_from_metadata(
                metadata(initial, datetime.now(timezone.utc) - timedelta(seconds=1)),
                refresh_using=fail_refresh, method="sentinel-disposable",
                advisory_timeout=5, mandatory_timeout=5)
            try:
                failed.get_frozen_credentials()
            except RuntimeError:
                results[stage] = {"status": "sdk_fail_closed_verified"}
            else:
                results[stage] = {"status": "unexpected_success"}

        # Real expiration: wait for both original tokens, not renewed ones.
        # Bound the wait to 16 minutes, with a monotonic deadline and wall-clock
        # verification. Never change emulator clock or forge token metadata.
        stage = "ServerExpiration"
        deadline = time.monotonic() + 960
        expiry = max(c["Expiration"] for c in sessions.values()) + timedelta(seconds=3)
        while datetime.now(timezone.utc) < expiry and time.monotonic() < deadline:
            time.sleep(min(5, max(0, (expiry - datetime.now(timezone.utc)).total_seconds())))
        for k in names:
            stage = "ServerExpiration_" + k
            if datetime.now(timezone.utc) < sessions[k]["Expiration"] + timedelta(seconds=3):
                results[stage] = {"status": "not_tested_within_bounded_window"}
                continue
            results[stage] = negative(lambda: scoped("sts", sessions[k]).get_caller_identity())
            stage = "PostExpiryReissue_" + k
            c = assume(k, "post-expiry")
            if c["AccessKeyId"] == sessions[k]["AccessKeyId"] or not identity(
                    scoped("sts", c), names[k], "post-expiry"):
                raise RuntimeError("Post-expiry reissue mismatch")
            results[stage] = {"status": "new_session_verified"}

        if not verified(results):
            raise SystemExit(1)
        if os.environ.get("SENTINEL_HANDOFF") == "1":
            # Dedicated runner tmpfs outside the checkout, runtime and artifacts.
            if os.getuid() == 0 or os.stat("/handoff").st_uid != os.getuid():
                raise RuntimeError("Private handoff required")
            for kind, source in sources.items():
                data = {k: source[k] for k in ("AccessKeyId", "SecretAccessKey")}
                fd = os.open("/handoff/" + kind, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as stream:
                    json.dump(dict(data, role=names[kind]), stream)
    except (ClientError, BotoCoreError) as exc:
        results[stage] = error(exc)
        raise SystemExit(1) from None
    except (RuntimeError, KeyError, TypeError, ValueError):
        results[stage] = {"status": "verification_failed"}
        raise RuntimeError("STS probe verification failed") from None
    finally:
        # No credentials, raw responses or role/session IDs in evidence.
        for key in ("CreateDisposableQueue", "CreateIdentities", "RolePermissions", "CreateIssuerKeys", "IssuerIdentity",
                    "AssumeRole_api", "AssumeRole_worker", "SessionIdentity_api",
                    "SessionIdentity_worker", "MissingToken_api", "MissingToken_worker",
                    "WrongToken_api", "WrongToken_worker", "CrossRole_api", "CrossRole_worker",
                    "Reissue_api", "Reissue_worker", "RoleQueueRoundtrip",
                    "ApiReceiveDenied", "WorkerSendDenied", "SDKRefresh_api", "SDKRefresh_worker",
                    "SDKRefreshFailure_api", "SDKRefreshFailure_worker",
                    "ServerExpiration_api", "ServerExpiration_worker",
                    "PostExpiryReissue_api", "PostExpiryReissue_worker"):
            results.setdefault(key, {"status": "not_run"})
        print(json.dumps({"scope": "disposable_sts_compatibility", "results": results},
                         sort_keys=True))


if __name__ == "__main__":
    main()
