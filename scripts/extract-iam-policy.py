"""Extract only materialized IAM policy JSON; never emit raw Terraform state."""
import json
import sys
from pathlib import Path

state = json.loads(Path(sys.argv[1]).read_text())
users = {"api": "sentinel-ingestion", "worker": "sentinel-worker"}
policies = {}
memberships = set()
for resource in state["resources"]:
    kind = resource["type"]
    if resource["mode"] != "managed":
        continue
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
json.dump({"policies": policies}, sys.stdout)
