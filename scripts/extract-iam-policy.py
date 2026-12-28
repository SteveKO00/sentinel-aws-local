"""Extract only materialized IAM policy JSON; never emit raw Terraform state."""
import json
import sys
from pathlib import Path

state = json.loads(Path(sys.argv[1]).read_text())
users = {"api": "sentinel-ingestion", "worker": "sentinel-worker"}
policies = {}
memberships = set()
key = None
index_key = None
index_table = None
encryption = None
logging = {}
logging_fields = {"aws_s3_bucket.access_logs":["bucket"],"aws_s3_bucket_public_access_block.access_logs":["bucket","block_public_acls","block_public_policy","ignore_public_acls","restrict_public_buckets"],"aws_s3_bucket_server_side_encryption_configuration.access_logs":["bucket","rule"],"aws_s3_bucket_versioning.access_logs":["bucket","versioning_configuration"],"aws_s3_bucket_policy.access_logs":["bucket","policy"],"aws_s3_bucket_logging.evidence":["bucket","target_bucket","target_prefix","target_grant"]}
for resource in state["resources"]:
    kind = resource["type"]
    if resource["mode"] != "managed":
        continue
    address = f"{kind}.{resource['name']}"
    if address in logging_fields:
        if address in logging or len(resource["instances"]) != 1:
            raise ValueError("Unexpected logging resource")
        attrs = resource["instances"][0]["attributes"]
        logging[address] = {name: attrs[name] for name in logging_fields[address]}
        continue
    if kind == "aws_dynamodb_table":
        if resource["name"] != "index" or len(resource["instances"]) != 1 or index_table is not None:
            raise ValueError("Unexpected index table")
        attrs = resource["instances"][0]["attributes"]
        index_table = {name: attrs[name] for name in ("name", "server_side_encryption", "point_in_time_recovery")}
    if kind == "aws_kms_key" and resource["name"] == "index":
        if len(resource["instances"]) != 1 or index_key is not None:
            raise ValueError("Unexpected index key")
        attrs = resource["instances"][0]["attributes"]
        index_key = {name: attrs[name] for name in ("arn", "description", "enable_key_rotation", "policy")}
        continue
    if kind in {"aws_kms_key", "aws_s3_bucket_server_side_encryption_configuration"}:
        if resource["name"] != "evidence" or len(resource["instances"]) != 1:
            raise ValueError("Unexpected encryption resource")
        attrs = resource["instances"][0]["attributes"]
        if kind == "aws_kms_key":
            if key is not None:
                raise ValueError("Duplicate key")
            key = {name: attrs[name] for name in ("arn", "description", "enable_key_rotation", "policy")}
        else:
            if encryption is not None:
                raise ValueError("Duplicate encryption configuration")
            encryption = {"bucket": attrs["bucket"], "rule": attrs["rule"]}
    if kind == "aws_iam_user_policy":
        raise ValueError("Direct user policy")
    if kind not in {"aws_iam_group_policy", "aws_iam_group_membership"}:
        continue
    role = resource["name"]
    instances = resource["instances"]
    if len(instances) != 1 or role not in users:
        raise ValueError("Unexpected IAM instances")
    attrs = instances[0]["attributes"]
    if attrs["group"] != f"sentinel-{role}-runtime":
        raise ValueError("Unexpected group binding")
    if kind == "aws_iam_group_membership":
        if role in memberships or attrs["users"] != [users[role]]:
            raise ValueError("Unexpected group membership")
        memberships.add(role)
    else:
        if role in policies:
            raise ValueError("Duplicate policy")
        policies[role] = json.loads(attrs["policy"])
if memberships != users.keys() or policies.keys() != users.keys():
    raise ValueError("Incomplete IAM bindings")
if key is None or encryption is None or index_key is None or index_table is None:
    raise ValueError("Missing encryption state")
if logging.keys() != logging_fields.keys():
    raise ValueError("Incomplete logging state")
json.dump({"logging": logging, "policies": policies, "key_arn": key["arn"], "key": key, "encryption": encryption, "index_key": index_key, "index_table": index_table}, sys.stdout)
