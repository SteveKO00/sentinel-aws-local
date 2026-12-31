"""Disposable issuer checks. Use a separate process for each role and phase."""
import json
import os
import re
import sys
from pathlib import Path

from botocore.credentials import RefreshableCredentials
from botocore.exceptions import BotoCoreError, ClientError
from botocore.session import Session

from bootstrap import ENDPOINT, client
from probe_sts_roles import ACCOUNT, CA, CONFIG, identity, scoped, session_data

KINDS = ("api", "worker")
ROOT = Path("/handoff")


def require(ok):
    if not ok:
        raise RuntimeError("Issuer invariant failed")


def read_source(kind):
    path = ROOT / kind
    require(path.is_file() and not path.is_symlink())
    info = path.stat()
    require(info.st_uid == os.getuid() and info.st_mode & 0o777 == 0o600)
    data = json.loads(path.read_text())
    require(re.fullmatch(r"sentinel-probe-" + kind + r"-[a-f0-9]{12}", data["role"]))
    require(all(isinstance(data[k], str) and data[k] for k in ("AccessKeyId", "SecretAccessKey")))
    return data


def revoke():
    require(client("sts").get_caller_identity()["Account"] == ACCOUNT)
    iam = client("iam")
    failed = False
    for kind in KINDS:
        try:
            data = read_source(kind)
            user = data["role"] + "-issuer"
            iam.delete_access_key(UserName=user, AccessKeyId=data["AccessKeyId"])
            result = iam.list_access_keys(UserName=user)
            require(not result.get("IsTruncated") and result["AccessKeyMetadata"] == [])
        except (BotoCoreError, ClientError, RuntimeError, KeyError, ValueError, OSError):
            failed = True
    require(not failed)


def isolated(kind, phase):
    require(kind in KINDS and phase in ("refresh", "revoked"))
    require(set(Path("/runtime").iterdir()) == {Path(CA)})
    require(set(ROOT.iterdir()) == {ROOT / kind})
    require(not any(k in os.environ for k in (
        "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
        "AWS_PROFILE", "AWS_SHARED_CREDENTIALS_FILE", "AWS_CONTAINER_CREDENTIALS_FULL_URI")))
    data = read_source(kind)
    role = data["role"]
    source = scoped("sts", data)

    def issue(target, name):
        response = source.assume_role(RoleArn=f"arn:aws:iam::{ACCOUNT}:role/{target}",
                                      RoleSessionName=name, DurationSeconds=900)
        return session_data(response)

    if phase == "revoked":
        try:
            issue(role, "after-revocation")
        except ClientError as exc:
            require(exc.response["Error"]["Code"] in {
                "InvalidClientTokenId", "UnrecognizedClientException", "AccessDenied",
                "AccessDeniedException", "SignatureDoesNotMatch", "InvalidAccessKeyId"})
            return
        raise RuntimeError("Revoked issuer still accepted")

    caller = source.get_caller_identity()
    require(caller["Account"] == ACCOUNT and caller["Arn"] == f"arn:aws:iam::{ACCOUNT}:user/{role}-issuer")
    other = "worker" if kind == "api" else "api"
    try:
        issue(role.replace("-" + kind + "-", "-" + other + "-"), "wrong-role")
    except ClientError as exc:
        require(exc.response["Error"]["Code"] in {"AccessDenied", "AccessDeniedException"})
    else:
        raise RuntimeError("Cross-role access")
    first = issue(role, "post-bootstrap")
    require(identity(scoped("sts", first), role, "post-bootstrap"))

    def metadata(creds):
        return {"access_key": creds["AccessKeyId"], "secret_key": creds["SecretAccessKey"],
                "token": creds["SessionToken"], "expiry_time": creds["Expiration"].isoformat()}

    def refresh():
        new = issue(role, "isolated-refresh")
        require(new["AccessKeyId"] != first["AccessKeyId"] and new["SessionToken"] != first["SessionToken"])
        return metadata(new)

    # Exercise mandatory SDK refresh immediately with the original STS expiry.
    # The independent STS probe waits for actual server expiration.
    sdk = Session()
    sdk._credentials = RefreshableCredentials.create_from_metadata(
        metadata(first), refresh_using=refresh, method="disposable-issuer",
        advisory_timeout=901, mandatory_timeout=901)
    sts = sdk.create_client("sts", endpoint_url=ENDPOINT, region_name="us-east-1",
                            verify=CA, config=CONFIG)
    require(identity(sts, role, "isolated-refresh"))


if __name__ == "__main__":
    phase, kind = sys.argv[1:]
    try:
        require(os.environ.get("SENTINEL_DISPOSABLE_CI") == "1" and os.getuid() != 0)
        require(os.environ.get("AWS_CA_BUNDLE") == CA and ENDPOINT == "https://127.0.0.1:9297")
        if phase == "revoke":
            revoke()
        else:
            isolated(kind, phase)
    except (BotoCoreError, ClientError, RuntimeError, KeyError, TypeError, ValueError, OSError) as exc:
        print(json.dumps({"phase": phase, "kind": kind, "error": type(exc).__name__}))
        raise SystemExit(1) from None
    print(json.dumps({"phase": phase, "kind": kind, "status": "verified"}))
