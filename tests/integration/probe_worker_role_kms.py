"""Disposable Worker assumed-role data-plane and KMS authorization probe."""
import hashlib
import json
import os
import re
import secrets
import time

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from worker_evidence import EXPECTED
from bootstrap import ENDPOINT, client
from probe_sts_roles import ACCOUNT, CA, error, identity, session_data

REGION = "us-east-1"
PREFIX = "evidence/v1/"
FLAGS = dict(BlockPublicAcls=True, IgnorePublicAcls=True,
             BlockPublicPolicy=True, RestrictPublicBuckets=True)
ACCESS_DENIED = {"AccessDenied", "AccessDeniedException", "KMSAccessDeniedException",
                 "KMS.AccessDeniedException", "KMS.AccessDenied", "UnauthorizedOperation",
                 "UnauthorizedException", "Forbidden", "403"}


def scoped(service, c):
    return boto3.client(
        service, endpoint_url=ENDPOINT, region_name=REGION, verify=CA,
        aws_access_key_id=c["AccessKeyId"], aws_secret_access_key=c["SecretAccessKey"],
        aws_session_token=c.get("SessionToken"),
        config=Config(proxies={}, ignore_configured_endpoint_urls=True,
                      s3={"addressing_style": "path"}, connect_timeout=3,
                      read_timeout=8, retries={"total_max_attempts": 1}),
    )


def check(results, name, call, denied=False):
    try:
        call()
    except (ClientError, BotoCoreError) as exc:
        outcome = error(exc)
        if denied and outcome.get("code") in ACCESS_DENIED:
            outcome["status"] = "authorization_rejected"
        results[name] = outcome
    except (RuntimeError, KeyError, TypeError, ValueError, AssertionError):
        results[name] = {"status": "verification_failed"}
    else:
        results[name] = {"status": "unexpected_success" if denied else "verified"}
    return results[name]["status"] in {"verified", "authorization_rejected"}


def require(condition):
    if not condition:
        raise RuntimeError("Probe verification mismatch")


def main():
    if (os.environ.get("SENTINEL_DISPOSABLE_CI") != "1" or
            os.environ.get("AWS_CA_BUNDLE") != CA or ENDPOINT != "https://127.0.0.1:9297"):
        raise RuntimeError("Disposable local CI required")
    require(client("sts").get_caller_identity()["Account"] == ACCOUNT)
    iam, s3, db, kms = (client(s) for s in ("iam", "s3", "dynamodb", "kms"))
    suffix = secrets.token_hex(8)
    bucket = "sentinel-role-evidence-" + suffix
    other_bucket = "sentinel-role-other-" + suffix
    table = "sentinel-role-index-" + suffix
    other_table = "sentinel-role-other-" + suffix
    role = "sentinel-worker-probe-" + suffix
    issuer = role + "-issuer"
    role_arn = f"arn:aws:iam::{ACCOUNT}:role/{role}"
    table_arn = f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/{table}"
    s3_scope = f"arn:aws:s3:::{bucket}/{PREFIX}*"
    results = {}
    stages = tuple(EXPECTED)
    stage = stages[0]
    try:
        key_policy = {"Version": "2012-10-17", "Statement": [{
            "Effect": "Allow", "Principal": {"AWS": f"arn:aws:iam::{ACCOUNT}:root"},
            "Action": "kms:*", "Resource": "*"}]}
        keys = {}
        for name in ("evidence", "index", "unrelated"):
            meta = kms.create_key(Description="Disposable role probe " + name,
                                  KeyUsage="ENCRYPT_DECRYPT", KeySpec="SYMMETRIC_DEFAULT",
                                  Policy=json.dumps(key_policy))["KeyMetadata"]
            arn = meta["Arn"]
            require(re.fullmatch(r"arn:aws:kms:us-east-1:000000000000:key/[A-Za-z0-9-]+", arn))
            require(json.loads(kms.get_key_policy(KeyId=arn, PolicyName="default")["Policy"]) == key_policy)
            keys[name] = arn
        require(len(set(keys.values())) == 3)
        results[stage] = {"status": "configuration_verified"}
        stage = "ConfigureBuckets"
        for name in (bucket, other_bucket):
            s3.create_bucket(Bucket=name)
            s3.put_public_access_block(Bucket=name, PublicAccessBlockConfiguration=FLAGS)
            require(s3.get_public_access_block(Bucket=name)["PublicAccessBlockConfiguration"] == FLAGS)
            s3.put_bucket_encryption(Bucket=name, ServerSideEncryptionConfiguration={
                "Rules": [{"ApplyServerSideEncryptionByDefault": {
                    "SSEAlgorithm": "aws:kms", "KMSMasterKeyID": keys["evidence"]},
                    "BucketKeyEnabled": False}]})
            rule, = s3.get_bucket_encryption(Bucket=name)["ServerSideEncryptionConfiguration"]["Rules"]
            require(rule["ApplyServerSideEncryptionByDefault"] == {
                "SSEAlgorithm": "aws:kms", "KMSMasterKeyID": keys["evidence"]})
            require(not rule.get("BucketKeyEnabled", False))
        results[stage] = {"status": "configuration_verified"}
        stage = "ConfigureTables"
        for name in (table, other_table):
            db.create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
                            AttributeDefinitions=[{"AttributeName": "source", "AttributeType": "S"},
                                                  {"AttributeName": "event_id", "AttributeType": "S"}],
                            KeySchema=[{"AttributeName": "source", "KeyType": "HASH"},
                                       {"AttributeName": "event_id", "KeyType": "RANGE"}],
                            SSESpecification={"Enabled": True, "SSEType": "KMS",
                                              "KMSMasterKeyId": keys["index"]})
            for _ in range(30):
                desc = db.describe_table(TableName=name)["Table"]
                sse = desc.get("SSEDescription", {})
                if desc["TableStatus"] == "ACTIVE" and sse.get("Status") == "ENABLED":
                    break
                time.sleep(1)
            else:
                raise RuntimeError("Encrypted table not ready")
            require(sse.get("SSEType") == "KMS" and sse.get("KMSMasterKeyArn") == keys["index"])
        results[stage] = {"status": "configuration_verified"}

        stage = "CreateRole"
        iam.create_user(UserName=issuer)
        trust = {"Version": "2012-10-17", "Statement": [{
            "Effect": "Allow", "Principal": {"AWS": f"arn:aws:iam::{ACCOUNT}:user/{issuer}"},
            "Action": "sts:AssumeRole"}]}
        iam.create_role(RoleName=role, AssumeRolePolicyDocument=json.dumps(trust))
        require(iam.get_role(RoleName=role)["Role"]["AssumeRolePolicyDocument"] == trust)
        grant = {"Version": "2012-10-17", "Statement": [{
            "Effect": "Allow", "Action": "sts:AssumeRole", "Resource": role_arn}]}
        iam.put_user_policy(UserName=issuer, PolicyName="assume-only", PolicyDocument=json.dumps(grant))
        require(iam.get_user_policy(UserName=issuer, PolicyName="assume-only")["PolicyDocument"] == grant)
        policy = {"Version": "2012-10-17", "Statement": [
            {"Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject"], "Resource": s3_scope},
            {"Effect": "Allow", "Action": ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"],
             "Resource": table_arn},
            {"Effect": "Allow", "Action": ["kms:GenerateDataKey", "kms:Decrypt"], "Resource": keys["evidence"],
             "Condition": {"StringEquals": {"kms:ViaService": f"s3.{REGION}.amazonaws.com"},
                           "StringLike": {"kms:EncryptionContext:aws:s3:arn": s3_scope}}},
            {"Effect": "Allow", "Action": ["kms:GenerateDataKey", "kms:Decrypt"], "Resource": keys["index"],
             "Condition": {"StringEquals": {
                 "kms:ViaService": f"dynamodb.{REGION}.amazonaws.com",
                 "kms:EncryptionContext:aws:dynamodb:tableName": table,
                 "kms:EncryptionContext:aws:dynamodb:subscriberId": ACCOUNT}}}]}
        iam.put_role_policy(RoleName=role, PolicyName="worker-scoped", PolicyDocument=json.dumps(policy))
        require(iam.get_role_policy(RoleName=role, PolicyName="worker-scoped")["PolicyDocument"] == policy)
        results[stage] = {"status": "configuration_verified"}
        stage = "AssumeRole"
        issuer_sts = scoped("sts", iam.create_access_key(UserName=issuer)["AccessKey"])
        require(issuer_sts.get_caller_identity()["Arn"] == f"arn:aws:iam::{ACCOUNT}:user/{issuer}")
        creds = session_data(issuer_sts.assume_role(RoleArn=role_arn, RoleSessionName="worker-data",
                                                   DurationSeconds=900))
        require(identity(scoped("sts", creds), role, "worker-data"))
        ws3, wdb, wkms = (scoped(s, creds) for s in ("s3", "dynamodb", "kms"))
        results[stage] = {"status": "identity_verified"}

        payload = secrets.token_bytes(32)
        digest = hashlib.sha256(payload).hexdigest()
        archive = PREFIX + digest + ".json"
        outside = "outside/" + suffix
        key = {"source": {"S": "role-probe"}, "event_id": {"S": suffix}}
        item = key | {"sha256": {"S": digest}, "s3_key": {"S": archive}, "state": {"S": "PENDING"}}

        def read_s3(c, b, k):
            with c.get_object(Bucket=b, Key=k)["Body"] as body:
                require(body.read() == payload)

        stage = "ProvisionerS3Control"
        s3.put_object(Bucket=bucket, Key=outside, Body=payload)
        s3.put_object(Bucket=other_bucket, Key=archive, Body=payload)
        read_s3(s3, bucket, outside)
        read_s3(s3, other_bucket, archive)
        results[stage] = {"status": "verified"}
        stage = "ProvisionerDDBControl"
        db.put_item(TableName=other_table, Item=item)
        require(db.get_item(TableName=other_table, Key=key, ConsistentRead=True).get("Item") == item)
        results[stage] = {"status": "verified"}

        def head():
            info = ws3.head_object(Bucket=bucket, Key=archive)
            require(info.get("ServerSideEncryption") == "aws:kms" and
                    info.get("SSEKMSKeyId") == keys["evidence"])

        def read_index(expected):
            require(wdb.get_item(TableName=table, Key=key, ConsistentRead=True).get("Item") == expected)

        def reserve():
            wdb.put_item(TableName=table, Item=item,
                         ConditionExpression="attribute_not_exists(#s) AND attribute_not_exists(event_id)",
                         ExpressionAttributeNames={"#s": "source"})

        def complete():
            wdb.update_item(TableName=table, Key=key, UpdateExpression="SET #st = :completed",
                            ConditionExpression="sha256 = :digest AND s3_key = :key AND (#st = :pending OR #st = :completed)",
                            ExpressionAttributeNames={"#st": "state"},
                            ExpressionAttributeValues={":digest": {"S": digest}, ":key": {"S": archive},
                                                       ":pending": {"S": "PENDING"}, ":completed": {"S": "COMPLETED"}})

        for name, op in (
            ("WorkerPutObject", lambda: ws3.put_object(Bucket=bucket, Key=archive, Body=payload, IfNoneMatch="*")),
            ("WorkerHeadObject", head),
            ("WorkerGetObject", lambda: read_s3(ws3, bucket, archive)),
            ("WorkerReserve", reserve),
            ("WorkerReadPending", lambda: read_index(item)),
            ("WorkerComplete", complete),
            ("WorkerReadCompleted", lambda: read_index(item | {"state": {"S": "COMPLETED"}})),
        ):
            check(results, name, op)

        # Direct KMS calls deliberately omit ViaService: an encryption context
        # matching the policy must not be sufficient to grant access.
        contexts = {"evidence": {"aws:s3:arn": f"arn:aws:s3:::{bucket}/{archive}"},
                    "index": {"aws:dynamodb:tableName": table, "aws:dynamodb:subscriberId": ACCOUNT}}
        ciphertexts = {k: kms.encrypt(KeyId=keys[k], Plaintext=payload,
                                      EncryptionContext=ctx)["CiphertextBlob"]
                       for k, ctx in contexts.items()}
        for name, op in (
            ("DenyOutsidePrefixPut", lambda: ws3.put_object(Bucket=bucket, Key=outside, Body=payload)),
            ("DenyOutsidePrefixGet", lambda: ws3.get_object(Bucket=bucket, Key=outside)["Body"].close()),
            ("DenyOtherBucketGet", lambda: ws3.get_object(Bucket=other_bucket, Key=archive)["Body"].close()),
            ("DenyDeleteObject", lambda: ws3.delete_object(Bucket=bucket, Key=archive)),
            ("DenyOtherTableGet", lambda: wdb.get_item(TableName=other_table, Key=key)),
            ("DenyDeleteItem", lambda: wdb.delete_item(TableName=table, Key=key)),
            ("DenyDirectEvidenceGenerateDataKey", lambda: wkms.generate_data_key(
                KeyId=keys["evidence"], KeySpec="AES_256", EncryptionContext=contexts["evidence"])),
            ("DenyDirectIndexGenerateDataKey", lambda: wkms.generate_data_key(
                KeyId=keys["index"], KeySpec="AES_256", EncryptionContext=contexts["index"])),
            ("DenyDirectEvidenceDecrypt", lambda: wkms.decrypt(KeyId=keys["evidence"],
                CiphertextBlob=ciphertexts["evidence"], EncryptionContext=contexts["evidence"])),
            ("DenyDirectIndexDecrypt", lambda: wkms.decrypt(KeyId=keys["index"],
                CiphertextBlob=ciphertexts["index"], EncryptionContext=contexts["index"])),
            ("DenyUnrelatedKeyGenerateDataKey", lambda: wkms.generate_data_key(
                KeyId=keys["unrelated"], KeySpec="AES_256", EncryptionContext=contexts["evidence"])),
        ):
            check(results, name, op, denied=True)

        # Isolate administrative authorization from data-plane authorization.
        # Only the randomly created, unrelated probe key is ever modified.
        admin_key = keys["unrelated"]

        def key_state():
            meta = kms.describe_key(KeyId=admin_key)["KeyMetadata"]
            require(meta["Arn"] == admin_key)
            require(meta["KeyState"] in {"Enabled", "Disabled"})
            require(meta["Enabled"] == (meta["KeyState"] == "Enabled"))
            return meta["KeyState"]

        def restore_key():
            if key_state() == "Disabled":
                kms.enable_key(KeyId=admin_key)
            require(key_state() == "Enabled")

        def admin_control():
            require(key_state() == "Enabled")
            try:
                kms.disable_key(KeyId=admin_key)
                require(key_state() == "Disabled")
            finally:
                restore_key()

        def admin_negative(name, state_name, caller):
            require(key_state() == "Enabled")
            try:
                check(results, name, lambda: caller.disable_key(KeyId=admin_key), denied=True)
                state = key_state()
                results[state_name] = {
                    "status": "verified" if state == "Enabled" else "unexpected_mutation",
                    "before": "Enabled", "after": state,
                }
            finally:
                restore_key()

        if check(results, "ProvisionerKMSAdminControl", admin_control):
            admin_negative("DenyKMSAdmin", "DenyKMSAdminState", wkms)
            # A separate session with an explicit session-policy deny for the
            # same operation. No additional permissions are granted.
            session_policy = {"Version": "2012-10-17", "Statement": [{
                "Effect": "Deny", "Action": "kms:DisableKey", "Resource": admin_key}]}
            explicit = session_data(issuer_sts.assume_role(
                RoleArn=role_arn, RoleSessionName="worker-admin-deny",
                DurationSeconds=900, Policy=json.dumps(session_policy)))
            require(identity(scoped("sts", explicit), role, "worker-admin-deny"))
            results["ExplicitDenySessionIdentity"] = {"status": "identity_verified"}
            admin_negative("DenyKMSAdminExplicit", "DenyKMSAdminExplicitState",
                           scoped("kms", explicit))

            # A fresh session under a read-back role policy isolates session
            # policy support. The same archive was readable before the deny.
            restricted = {"Version": policy["Version"], "Statement": [
                *policy["Statement"],
                {"Effect": "Deny", "Action": "kms:DisableKey", "Resource": admin_key},
                {"Effect": "Deny", "Action": "s3:GetObject",
                 "Resource": f"arn:aws:s3:::{bucket}/{archive}"},
            ]}
            iam.put_role_policy(RoleName=role, PolicyName="worker-scoped",
                                PolicyDocument=json.dumps(restricted))
            require(iam.get_role_policy(RoleName=role, PolicyName="worker-scoped")[
                "PolicyDocument"] == restricted)
            results["RoleDenyPolicy"] = {"status": "configuration_verified"}
            denied = session_data(issuer_sts.assume_role(
                RoleArn=role_arn, RoleSessionName="worker-role-deny", DurationSeconds=900))
            require(denied["AccessKeyId"] not in (creds["AccessKeyId"], explicit["AccessKeyId"]))
            require(identity(scoped("sts", denied), role, "worker-role-deny"))
            results["RoleDenyIdentity"] = {"status": "identity_verified"}
            check(results, "DenyRoleGetObject",
                  lambda: read_s3(scoped("s3", denied), bucket, archive), denied=True)
            admin_negative("DenyKMSAdminRole", "DenyKMSAdminRoleState", scoped("kms", denied))
    except (ClientError, BotoCoreError) as exc:
        results["setup_or_control_error"] = error(exc)
    except (RuntimeError, KeyError, TypeError, ValueError):
        results["setup_or_control_error"] = {"status": "verification_failed"}
    finally:
        for name in stages:
            results.setdefault(name, {"status": "not_run"})
        # No key identifiers, payload, ciphertext, access keys or tokens emitted.
        print(json.dumps({"scope": "disposable_worker_role_kms", "results": results}, sort_keys=True))


if __name__ == "__main__":
    main()
