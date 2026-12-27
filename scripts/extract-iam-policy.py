"""Extract only materialized IAM policy JSON; never emit raw Terraform state."""
import json
import sys
from pathlib import Path

state = json.loads(Path(sys.argv[1]).read_text())
policies = {}
for resource in state["resources"]:
    if resource["type"] == "aws_iam_user_policy" and resource["mode"] == "managed":
        instances = resource["instances"]
        if len(instances) != 1 or resource["name"] in policies:
            raise ValueError("Unexpected policy instances")
        policies[resource["name"]] = json.loads(instances[0]["attributes"]["policy"])
json.dump({"policies": policies}, sys.stdout)
