"""Isolated STS compatibility probe; never supplies credentials to applications."""
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone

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
    stage = "CreateIdentities"
    try:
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
        stage = "CreateIssuerKeys"
        issuers = {k: scoped("sts", iam.create_access_key(UserName=users[k])["AccessKey"])
                   for k in names}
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

        # Exercise SDK refresh with an intentionally short local cache lifetime.
        # This does not alter STS token expiry or claim server-side expiration.
        stage = "SDKRefresh"
        k = "api"
        initial = sessions[k]
        def metadata(c, expiry):
            return {"access_key": c["AccessKeyId"], "secret_key": c["SecretAccessKey"],
                    "token": c["SessionToken"], "expiry_time": expiry.isoformat()}
        from datetime import timedelta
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

        stage = "SDKRefreshFailure"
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

        # AWS AssumeRole minimum is 900s. Wait only if emulator actually
        # returns a short expiry; otherwise record real expiry as untested.
        stage = "ServerExpiration"
        remaining = (initial["Expiration"] - datetime.now(timezone.utc)).total_seconds()
        if remaining <= 30:
            time.sleep(max(0, remaining) + 2)
            results[stage] = negative(lambda: scoped("sts", initial).get_caller_identity())
        else:
            results[stage] = {"status": "not_tested_within_bounded_window",
                              "remaining_seconds": int(remaining)}
    except (ClientError, BotoCoreError) as exc:
        results[stage] = error(exc)
    except (RuntimeError, KeyError, TypeError, ValueError):
        results[stage] = {"status": "verification_failed"}
        raise RuntimeError("STS probe verification failed") from None
    finally:
        # No tokens, keys, raw responses or role/session IDs leave the process.
        for key in ("CreateIdentities", "CreateIssuerKeys", "IssuerIdentity",
                    "AssumeRole_api", "AssumeRole_worker", "SessionIdentity_api",
                    "SessionIdentity_worker", "MissingToken_api", "MissingToken_worker",
                    "WrongToken_api", "WrongToken_worker", "CrossRole_api", "CrossRole_worker",
                    "Reissue_api", "Reissue_worker", "SDKRefresh", "SDKRefreshFailure",
                    "ServerExpiration"):
            results.setdefault(key, {"status": "not_run"})
        print(json.dumps({"scope": "disposable_sts_compatibility", "results": results},
                         sort_keys=True))


if __name__ == "__main__":
    main()
