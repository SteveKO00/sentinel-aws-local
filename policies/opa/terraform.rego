package terraform

import rego.v1

# Fail closed for the deliberately small local resource inventory.
expected := {
    "aws_sqs_queue.dlq": "aws_sqs_queue",
    "aws_sqs_queue.events": "aws_sqs_queue",
    "aws_s3_bucket.evidence": "aws_s3_bucket",
    "aws_s3_bucket_versioning.evidence": "aws_s3_bucket_versioning",
    "aws_s3_bucket_public_access_block.evidence": "aws_s3_bucket_public_access_block",
    "aws_dynamodb_table.index": "aws_dynamodb_table",
    "aws_iam_user.api": "aws_iam_user",
    "aws_iam_user.worker": "aws_iam_user",
    "aws_iam_group.api": "aws_iam_group",
    "aws_iam_group.worker": "aws_iam_group",
    "aws_iam_group_membership.api": "aws_iam_group_membership",
    "aws_iam_group_membership.worker": "aws_iam_group_membership",
    "aws_iam_group_policy.api": "aws_iam_group_policy",
    "aws_iam_group_policy.worker": "aws_iam_group_policy",
}

changes := object.get(input, "resource_changes", [])

deny contains "invalid or incomplete Terraform plan" if {
    object.get(input, "errored", true) != false
}
deny contains "invalid or incomplete Terraform plan" if {
    object.get(input, "complete", false) != true
}
deny contains "resource inventory mismatch" if {
    {r.address | some r in changes} != object.keys(expected)
}
deny contains "unexpected resource or operation" if {
    some r in changes
    not valid_change(r)
}
valid_change(r) if {
    r.type == expected[r.address]
    r.mode == "managed"
    r.change.actions == ["create"]
    is_object(r.change.after)
}

public_flags := {"block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"}

deny contains "public access block must enable all four flags" if {
    some r in changes
    r.address == "aws_s3_bucket_public_access_block.evidence"
    some flag in public_flags
    object.get(r.change.after, flag, false) != true
}
deny contains "incorrect evidence bucket" if {
    some r in changes
    r.address == "aws_s3_bucket.evidence"
    r.change.after.bucket != "sentinel-evidence"
}
# IAM policy JSON uses known local account, region and resource names.
# Check references as well as the complete materialized policy before apply.
policy_refs := {
    "aws_iam_group_membership.api": {"aws_iam_group.api.name", "aws_iam_user.api.name"},
    "aws_iam_group_membership.worker": {"aws_iam_group.worker.name", "aws_iam_user.worker.name"},
    "aws_iam_group_policy.api": {"aws_sqs_queue.events.name", "aws_iam_group.api.name"},
    "aws_iam_group_policy.worker": {"aws_sqs_queue.events.name", "aws_s3_bucket.evidence.bucket", "aws_dynamodb_table.index.name", "aws_iam_group.worker.name"},
}
config_resources := object.get(object.get(object.get(input, "configuration", {}), "root_module", {}), "resources", [])
deny contains "IAM configuration references missing or unexpected" if {
    some address, refs in policy_refs
    not correct_references(address, refs)
}
is_iam_reference(v) if endswith(v, ".arn")
is_iam_reference(v) if endswith(v, ".name")
is_iam_reference(v) if endswith(v, ".bucket")

correct_references(address, refs) if {
    some r in config_resources
    r.address == address
    actual := {v | some field in ["policy", "group", "users"]; some v in r.expressions[field].references; is_iam_reference(v)}
    actual == refs
}

# Separate, fail-closed check on the actual materialized policy documents
# read from Terraform state after apply. Never publish the state.
allowed := {
    "api": {"sqs:SendMessage"},
    "worker": {"sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "s3:PutObject", "s3:GetObject", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"},
}
resource_for(action) := "arn:aws:sqs:us-east-1:000000000000:sentinel-events" if startswith(action, "sqs:")
resource_for(action) := "arn:aws:s3:::sentinel-evidence/evidence/v1/*" if startswith(action, "s3:")
resource_for(action) := "arn:aws:dynamodb:us-east-1:000000000000:table/sentinel-index" if startswith(action, "dynamodb:")
as_array(x) := x if is_array(x)
as_array(x) := [x] if is_string(x)

valid_statement(s, role) if {
    object.keys(s) == {"Effect", "Action", "Resource"}
    s.Effect == "Allow"
    actions := as_array(s.Action)
    count(actions) > 0
    every a in actions {
        a in allowed[role]
        as_array(s.Resource) == [resource_for(a)]
    }
}
valid_policy(p, role) if {
    object.keys(p) == {"Version", "Statement"}
    p.Version == "2012-10-17"
    is_array(p.Statement)
    every s in p.Statement {
        valid_statement(s, role)
    }
    actual := {a | some s in p.Statement; some a in as_array(s.Action)}
    actual == allowed[role]
}

iam_deny contains "missing or unexpected IAM policy" if {
    object.keys(object.get(input, "policies", {})) != {"api", "worker"}
}
iam_deny contains "IAM policy violates exact action/resource allowlist" if {
    some role in {"api", "worker"}
    not valid_policy(input.policies[role], role)
}

# SSE-SQS is required explicitly for both local queues. Missing/unknown is denied.
deny contains "SQS managed encryption must be enabled" if {
    some r in changes
    r.address in {"aws_sqs_queue.dlq", "aws_sqs_queue.events"}
    object.get(r.change.after, "sqs_managed_sse_enabled", false) != true
}

# Require known, explicit versioning and recovery settings in the local plan.
deny contains "S3 evidence versioning must be enabled" if {
    some r in changes
    r.address == "aws_s3_bucket_versioning.evidence"
    not enabled_versioning(r.change.after)
}
enabled_versioning(after) if {
    count(after.versioning_configuration) == 1
    after.versioning_configuration[0].status == "Enabled"
}
deny contains "DynamoDB point-in-time recovery must be enabled" if {
    some r in changes
    r.address == "aws_dynamodb_table.index"
    not enabled_pitr(r.change.after)
}
enabled_pitr(after) if {
    count(after.point_in_time_recovery) == 1
    after.point_in_time_recovery[0].enabled == true
}

# Require the complete policy and correct user binding before apply.
deny contains "IAM plan policy or user binding violates allowlist" if {
    some role in {"api", "worker"}
    not valid_planned_iam(role)
}
valid_planned_iam(role) if {
    some r in changes
    r.address == sprintf("aws_iam_group_policy.%s", [role])
    valid_policy(json.unmarshal(r.change.after.policy), role)
    group_name := sprintf("sentinel-%s-runtime", [role])
    r.change.after.group == group_name
    some membership in changes
    membership.address == sprintf("aws_iam_group_membership.%s", [role])
    membership.change.after.group == group_name
    membership.change.after.users == [runtime_user_name[role]]
}
runtime_user_name := {"api": "sentinel-ingestion", "worker": "sentinel-worker"}
