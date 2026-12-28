package terraform

import rego.v1

# Fail closed for the deliberately small local resource inventory.
expected := {
    "aws_sqs_queue.dlq": "aws_sqs_queue",
    "aws_sqs_queue.events": "aws_sqs_queue",
    "aws_s3_bucket.evidence": "aws_s3_bucket",
    "aws_s3_bucket.access_logs": "aws_s3_bucket",
    "aws_s3_bucket_public_access_block.access_logs": "aws_s3_bucket_public_access_block",
    "aws_s3_bucket_server_side_encryption_configuration.access_logs": "aws_s3_bucket_server_side_encryption_configuration",
    "aws_s3_bucket_versioning.access_logs": "aws_s3_bucket_versioning",
    "aws_s3_bucket_policy.access_logs": "aws_s3_bucket_policy",
    "aws_s3_bucket_logging.evidence": "aws_s3_bucket_logging",
    "aws_kms_key.evidence": "aws_kms_key",
    "aws_kms_key.index": "aws_kms_key",
    "aws_s3_bucket_server_side_encryption_configuration.evidence": "aws_s3_bucket_server_side_encryption_configuration",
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
    not r.address in {"aws_kms_key.evidence", "aws_kms_key.index"}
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
    "aws_iam_group_policy.worker": {"aws_sqs_queue.events.name", "aws_s3_bucket.evidence.bucket", "aws_dynamodb_table.index.name", "aws_iam_group.worker.name", "aws_kms_key.evidence.arn", "aws_kms_key.index.arn"},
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
    "worker": {"sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "s3:PutObject", "s3:GetObject", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "kms:GenerateDataKey", "kms:Decrypt"},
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
valid_policy(p, role, key_arn, index_arn) if {
    object.keys(p) == {"Version", "Statement"}
    p.Version == "2012-10-17"
    is_array(p.Statement)
    every s in p.Statement {
        valid_scoped_statement(s, role, key_arn, index_arn)
    }
    actual := {a | some s in p.Statement; some a in as_array(s.Action)}
    actual == allowed[role]
    required_kms_scopes(p, role, key_arn, index_arn)
}

iam_deny contains "missing or unexpected IAM policy" if {
    object.keys(object.get(input, "policies", {})) != {"api", "worker"}
}
iam_deny contains "IAM policy violates exact action/resource allowlist" if {
    some role in {"api", "worker"}
    not valid_policy(input.policies[role], role, input.key_arn, input.index_key.arn)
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
    valid_policy(json.unmarshal(r.change.after.policy), role, planned_key_arn, planned_index_arn)
    group_name := sprintf("sentinel-%s-runtime", [role])
    r.change.after.group == group_name
    some membership in changes
    membership.address == sprintf("aws_iam_group_membership.%s", [role])
    membership.change.after.group == group_name
    membership.change.after.users == [runtime_user_name[role]]
}
runtime_user_name := {"api": "sentinel-ingestion", "worker": "sentinel-worker"}

# The first phase can create ONLY the dedicated key. The second phase must
# retain that key unchanged and validate its actual ARN before granting access.
key_policy := {"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"AWS":"arn:aws:iam::000000000000:root"},"Action":"kms:*","Resource":"*"}]}
kms_condition := {"StringEquals":{"kms:ViaService":"s3.us-east-1.amazonaws.com"},"StringLike":{"kms:EncryptionContext:aws:s3:arn":"arn:aws:s3:::sentinel-evidence/evidence/v1/*"}}
valid_key_config(after) if {
    after.description == "Sentinel evidence encryption"
    after.enable_key_rotation == true
    json.unmarshal(after.policy) == key_policy
}
valid_key_arn(arn) if regex.match("^arn:aws:kms:us-east-1:000000000000:key/[A-Za-z0-9-]+$", arn)
key_changes := [r | some r in changes; r.address == "aws_kms_key.evidence"]
planned_key_arn := key_changes[0].change.after.arn if {
    count(key_changes) == 1
    valid_key_arn(key_changes[0].change.after.arn)
}
valid_change(r) if {
    r.address == "aws_kms_key.evidence"
    r.type == "aws_kms_key"
    r.mode == "managed"
    r.change.actions == ["no-op"]
    valid_key_config(r.change.after)
    valid_key_arn(r.change.after.arn)
}
valid_key_phase if {
    input.errored == false
    count(changes) == 2
    {r.address | some r in changes} == {"aws_kms_key.evidence", "aws_kms_key.index"}
    every r in changes {
        r.type == "aws_kms_key"
        r.mode == "managed"
        r.change.actions == ["create"]
        valid_key_for_address(r.address, r.change.after)
    }
}
key_deny contains "invalid isolated KMS key plan" if not valid_key_phase
valid_statement_for_key(s, role, key_arn) if valid_statement(s, role)
valid_statement_for_key(s, role, key_arn) if {
    role == "worker"
    valid_key_arn(key_arn)
    object.keys(s) == {"Effect", "Action", "Resource", "Condition"}
    s.Effect == "Allow"
    {a | some a in as_array(s.Action)} == {"kms:GenerateDataKey", "kms:Decrypt"}
    as_array(s.Resource) == [key_arn]
    s.Condition == kms_condition
}
valid_encryption(after, arn) if {
    valid_key_arn(arn)
    count(after.rule) == 1
    rule := after.rule[0]
    rule.bucket_key_enabled == false
    count(rule.apply_server_side_encryption_by_default) == 1
    rule.apply_server_side_encryption_by_default[0] == {"sse_algorithm": "aws:kms", "kms_master_key_id": arn}
}
deny contains "S3 evidence SSE-KMS configuration invalid" if {
    not valid_planned_encryption
}
valid_planned_encryption if {
    some r in changes
    r.address == "aws_s3_bucket_server_side_encryption_configuration.evidence"
    valid_encryption(r.change.after, planned_key_arn)
    some c in config_resources
    c.address == r.address
    "aws_s3_bucket.evidence.id" in c.expressions.bucket.references
}
iam_deny contains "KMS key or encryption state invalid" if not valid_key_state
valid_key_state if {
    valid_key_arn(input.key_arn)
    valid_key_config(input.key)
    input.key.arn == input.key_arn
    input.encryption.bucket == "sentinel-evidence"
    valid_encryption(input.encryption, input.key_arn)
}

valid_key_for_address(address, after) if {
    address == "aws_kms_key.evidence"
    valid_key_config(after)
}
valid_key_for_address(address, after) if {
    address == "aws_kms_key.index"
    valid_index_key(after)
}
valid_index_key(after) if {
    after.description == "Sentinel index encryption"
    after.enable_key_rotation == true
    json.unmarshal(after.policy) == key_policy
}
valid_change(r) if {
    r.address == "aws_kms_key.index"
    r.type == "aws_kms_key"
    r.mode == "managed"
    r.change.actions == ["no-op"]
    valid_index_key(r.change.after)
    valid_key_arn(r.change.after.arn)
}
index_changes := [r | some r in changes; r.address == "aws_kms_key.index"]
planned_index_arn := index_changes[0].change.after.arn if {
    count(index_changes) == 1
    valid_key_arn(index_changes[0].change.after.arn)
}
valid_index_encryption(after, arn, evidence_arn) if {
    valid_key_arn(arn)
    valid_key_arn(evidence_arn)
    arn != evidence_arn
    after.name == "sentinel-index"
    count(after.server_side_encryption) == 1
    after.server_side_encryption[0].enabled == true
    after.server_side_encryption[0].kms_key_arn == arn
    enabled_pitr(after)
}
valid_planned_index if {
    some r in changes
    r.address == "aws_dynamodb_table.index"
    valid_index_encryption(r.change.after, planned_index_arn, planned_key_arn)
}
deny contains "DynamoDB dedicated KMS or PITR invalid" if not valid_planned_index
valid_index_state if {
    valid_index_key(input.index_key)
    valid_index_encryption(input.index_table, input.index_key.arn, input.key_arn)
}
iam_deny contains "DynamoDB dedicated KMS state invalid" if not valid_index_state

# Index access is separate from evidence access. No wildcard resources, direct
# KMS calls, or key administration are granted to a runtime identity.
index_kms_condition := {"StringEquals":{"kms:ViaService":"dynamodb.us-east-1.amazonaws.com","kms:EncryptionContext:aws:dynamodb:tableName":"sentinel-index","kms:EncryptionContext:aws:dynamodb:subscriberId":"000000000000"}}
valid_index_statement(s, role, arn) if {
    role == "worker"
    valid_key_arn(arn)
    object.keys(s) == {"Effect", "Action", "Resource", "Condition"}
    s.Effect == "Allow"
    {a | some a in as_array(s.Action)} == {"kms:GenerateDataKey", "kms:Decrypt"}
    as_array(s.Resource) == [arn]
    s.Condition == index_kms_condition
}
valid_scoped_statement(s, role, evidence_arn, index_arn) if valid_statement_for_key(s, role, evidence_arn)
valid_scoped_statement(s, role, evidence_arn, index_arn) if valid_index_statement(s, role, index_arn)
required_kms_scopes(p, role, evidence_arn, index_arn) if role == "api"
required_kms_scopes(p, role, evidence_arn, index_arn) if {
    role == "worker"
    valid_key_arn(evidence_arn)
    valid_key_arn(index_arn)
    evidence_arn != index_arn
    some s in p.Statement
    valid_statement_for_key(s, role, evidence_arn)
    s.Condition == kms_condition
    some d in p.Statement
    valid_index_statement(d, role, index_arn)
}

# Exact logging destination inventory; no runtime identity receives log access.
logging_addresses := ["aws_s3_bucket.access_logs","aws_s3_bucket_public_access_block.access_logs","aws_s3_bucket_server_side_encryption_configuration.access_logs","aws_s3_bucket_versioning.access_logs","aws_s3_bucket_policy.access_logs","aws_s3_bucket_logging.evidence"]

log_policy := {"Version":"2012-10-17","Statement":[{"Sid":"AllowSourceLogDelivery","Effect":"Allow","Principal":{"Service":"logging.s3.amazonaws.com"},"Action":"s3:PutObject","Resource":"arn:aws:s3:::sentinel-access-logs/access/evidence/*","Condition":{"ArnLike":{"aws:SourceArn":"arn:aws:s3:::sentinel-evidence"},"StringEquals":{"aws:SourceAccount":"000000000000"}}}]}

valid_logging(m) if {
    is_object(m)
    object.keys(m) == {a | some a in logging_addresses}
    m["aws_s3_bucket.access_logs"].bucket == "sentinel-access-logs"
    block := m["aws_s3_bucket_public_access_block.access_logs"]
    block.bucket == "sentinel-access-logs"
    every flag in public_flags {
        block[flag] == true
    }
    enc := m["aws_s3_bucket_server_side_encryption_configuration.access_logs"]
    enc.bucket == "sentinel-access-logs"
    count(enc.rule) == 1
    enc.rule[0].bucket_key_enabled == false
    count(enc.rule[0].apply_server_side_encryption_by_default) == 1
    encryption_default := enc.rule[0].apply_server_side_encryption_by_default[0]
    encryption_default.sse_algorithm == "AES256"
    object.get(encryption_default, "kms_master_key_id", "") in {"", null}
    versioning := m["aws_s3_bucket_versioning.access_logs"]
    versioning.bucket == "sentinel-access-logs"
    enabled_versioning(versioning)
    policy := m["aws_s3_bucket_policy.access_logs"]
    policy.bucket == "sentinel-access-logs"
    json.unmarshal(policy.policy) == log_policy
    logging := m["aws_s3_bucket_logging.evidence"]
    logging.bucket == "sentinel-evidence"
    logging.target_bucket == "sentinel-access-logs"
    logging.target_prefix == "access/evidence/"
    object.get(logging, "target_grant", []) == []
}

planned_logging := {r.address: r.change.after | some r in changes; r.address in logging_addresses}
deny contains "S3 access logging configuration invalid" if not valid_logging(planned_logging)
iam_deny contains "S3 access logging state invalid" if not valid_logging(object.get(input, "logging", {}))
