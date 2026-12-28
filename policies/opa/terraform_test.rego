package terraform_test
import rego.v1
import data.terraform

api := {"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":["sqs:SendMessage"],"Resource":"arn:aws:sqs:us-east-1:000000000000:sentinel-events"}]}
worker := {"Version":"2012-10-17","Statement":[
    {"Effect":"Allow","Action":["sqs:ReceiveMessage","sqs:DeleteMessage","sqs:ChangeMessageVisibility"],"Resource":"arn:aws:sqs:us-east-1:000000000000:sentinel-events"},
    {"Effect":"Allow","Action":["s3:PutObject","s3:GetObject"],"Resource":"arn:aws:s3:::sentinel-evidence/evidence/v1/*"},
    {"Effect":"Allow","Action":["dynamodb:GetItem","dynamodb:PutItem","dynamodb:UpdateItem"],"Resource":"arn:aws:dynamodb:us-east-1:000000000000:table/sentinel-index"},
    {"Effect":"Allow","Action":["kms:GenerateDataKey","kms:Decrypt"],"Resource":"arn:aws:kms:us-east-1:000000000000:key/12345678-1234-1234-1234-123456789012","Condition":{"StringEquals":{"kms:ViaService":"s3.us-east-1.amazonaws.com"},"StringLike":{"kms:EncryptionContext:aws:s3:arn":"arn:aws:s3:::sentinel-evidence/evidence/v1/*"}}},
    {"Effect":"Allow","Action":["kms:GenerateDataKey","kms:Decrypt"],"Resource":"arn:aws:kms:us-east-1:000000000000:key/87654321-4321-4321-4321-210987654321","Condition":{"StringEquals":{"kms:ViaService":"dynamodb.us-east-1.amazonaws.com","kms:EncryptionContext:aws:dynamodb:tableName":"sentinel-index","kms:EncryptionContext:aws:dynamodb:subscriberId":"000000000000"}}}
]}
key_arn := "arn:aws:kms:us-east-1:000000000000:key/12345678-1234-1234-1234-123456789012"
key := {"arn": key_arn, "description": "Sentinel evidence encryption", "enable_key_rotation": true, "policy": json.marshal(terraform.key_policy)}
encryption := {"bucket":"sentinel-evidence","rule":[{"bucket_key_enabled":false,"apply_server_side_encryption_by_default":[{"sse_algorithm":"aws:kms","kms_master_key_id":key_arn}]}]}
index_arn := "arn:aws:kms:us-east-1:000000000000:key/87654321-4321-4321-4321-210987654321"
index_key := object.union(key, {"arn":index_arn,"description":"Sentinel index encryption"})
index_table := {"name":"sentinel-index","server_side_encryption":[{"enabled":true,"kms_key_arn":index_arn}],"point_in_time_recovery":[{"enabled":true}]}
baseline := {"logging":logging_fixture,"index_key":index_key,"index_table":index_table,"policies":{"api":api,"worker":worker},"key_arn":key_arn,"key":key,"encryption":encryption}

test_iam_baseline if {
    violations := terraform.iam_deny with input as baseline
    count(violations) == 0
}
test_iam_wildcard_denied if {
    bad := object.union(api, {"Statement":[{"Effect":"Allow","Action":"sqs:*","Resource":"*"}]})
    violations := terraform.iam_deny with input as object.union(baseline, {"policies":{"api":bad,"worker":worker}})
    count(violations) > 0
}
test_iam_wrong_resource_denied if {
    bad := object.union(api, {"Statement":[{"Effect":"Allow","Action":"sqs:SendMessage","Resource":"*"}]})
    violations := terraform.iam_deny with input as object.union(baseline, {"policies":{"api":bad,"worker":worker}})
    count(violations) > 0
}
test_missing_policy_denied if {
    violations := terraform.iam_deny with input as {"policies":{"api":api}}
    count(violations) > 0
}
test_empty_plan_denied if {
    violations := terraform.deny with input as {}
    count(violations) > 0
}
test_public_access_denied if {
    bad := {"resource_changes":[{"address":"aws_s3_bucket_public_access_block.evidence","change":{"after":{"block_public_acls":false}}}]}
    violations := terraform.deny with input as bad
    "public access block must enable all four flags" in violations
}

test_queue_encryption_disabled_denied if {
    bad := {"resource_changes":[{"address":"aws_sqs_queue.events","change":{"after":{"sqs_managed_sse_enabled":false}}}]}
    violations := terraform.deny with input as bad
    "SQS managed encryption must be enabled" in violations
}
test_queue_encryption_missing_denied if {
    bad := {"resource_changes":[{"address":"aws_sqs_queue.dlq","change":{"after":{}}}]}
    violations := terraform.deny with input as bad
    "SQS managed encryption must be enabled" in violations
}
test_queue_encryption_enabled if {
    good := {"resource_changes":[
        {"address":"aws_sqs_queue.events","change":{"after":{"sqs_managed_sse_enabled":true}}},
        {"address":"aws_sqs_queue.dlq","change":{"after":{"sqs_managed_sse_enabled":true}}}
    ]}
    violations := terraform.deny with input as good
    not "SQS managed encryption must be enabled" in violations
}

test_versioning_disabled_denied if {
    bad := {"resource_changes":[{"address":"aws_s3_bucket_versioning.evidence","change":{"after":{"versioning_configuration":[{"status":"Suspended"}]}}}]}
    violations := terraform.deny with input as bad
    "S3 evidence versioning must be enabled" in violations
}
test_pitr_missing_denied if {
    bad := {"resource_changes":[{"address":"aws_dynamodb_table.index","change":{"after":{}}}]}
    violations := terraform.deny with input as bad
    "DynamoDB point-in-time recovery must be enabled" in violations
}
test_recovery_controls_enabled if {
    good := {"resource_changes":[
        {"address":"aws_s3_bucket_versioning.evidence","change":{"after":{"versioning_configuration":[{"status":"Enabled"}]}}},
        {"address":"aws_dynamodb_table.index","change":{"after":{"point_in_time_recovery":[{"enabled":true}]}}}
    ]}
    violations := terraform.deny with input as good
    not "S3 evidence versioning must be enabled" in violations
    not "DynamoDB point-in-time recovery must be enabled" in violations
}

planned_iam := {"resource_changes": [
    {"address": "aws_iam_group_policy.api", "change": {"after": {"policy": json.marshal(api), "group": "sentinel-api-runtime"}}},
    {"address": "aws_iam_group_policy.worker", "change": {"after": {"policy": json.marshal(worker), "group": "sentinel-worker-runtime"}}},
    {"address": "aws_iam_group_membership.api", "change": {"after": {"group": "sentinel-api-runtime", "users": ["sentinel-ingestion"]}}},
    {"address": "aws_iam_group_membership.worker", "change": {"after": {"group": "sentinel-worker-runtime", "users": ["sentinel-worker"]}}},
    {"address":"aws_kms_key.evidence","change":{"after":key}},
    {"address":"aws_kms_key.index","change":{"after":index_key}}
]}
test_known_plan_iam_allowed if {
    violations := terraform.deny with input as planned_iam
    not "IAM plan policy or user binding violates allowlist" in violations
}
test_unknown_plan_iam_denied if {
    bad := {"resource_changes": [{"address": "aws_iam_group_policy.api", "change": {"after": {"group": "sentinel-api-runtime"}}}, planned_iam.resource_changes[1], planned_iam.resource_changes[2], planned_iam.resource_changes[3], planned_iam.resource_changes[4], planned_iam.resource_changes[5]]}
    violations := terraform.deny with input as bad
    "IAM plan policy or user binding violates allowlist" in violations
}
test_wrong_plan_user_denied if {
    bad := {"resource_changes": [{"address": "aws_iam_group_policy.api", "change": {"after": {"policy": json.marshal(api), "group": "sentinel-worker-runtime"}}}, planned_iam.resource_changes[1], planned_iam.resource_changes[2], planned_iam.resource_changes[3], planned_iam.resource_changes[4], planned_iam.resource_changes[5]]}
    violations := terraform.deny with input as bad
    "IAM plan policy or user binding violates allowlist" in violations
}
test_wildcard_plan_policy_denied if {
    bad_policy := object.union(api, {"Statement": [{"Effect": "Allow", "Action": "sqs:*", "Resource": "*"}]})
    bad := {"resource_changes": [{"address": "aws_iam_group_policy.api", "change": {"after": {"policy": json.marshal(bad_policy), "group": "sentinel-api-runtime"}}}, planned_iam.resource_changes[1], planned_iam.resource_changes[2], planned_iam.resource_changes[3], planned_iam.resource_changes[4], planned_iam.resource_changes[5]]}
    violations := terraform.deny with input as bad
    "IAM plan policy or user binding violates allowlist" in violations
}

test_extra_group_member_denied if {
    bad := json.patch(planned_iam, [{"op": "add", "path": "/resource_changes/2/change/after/users/-", "value": "sentinel-worker"}])
    violations := terraform.deny with input as bad
    "IAM plan policy or user binding violates allowlist" in violations
}

test_swapped_membership_denied if {
    bad := json.patch(planned_iam, [{"op": "replace", "path": "/resource_changes/3/change/after/group", "value": "sentinel-api-runtime"}])
    violations := terraform.deny with input as bad
    "IAM plan policy or user binding violates allowlist" in violations
}


test_kms_phase_allowed if {
    p := {"errored":false,"resource_changes":[{"address":"aws_kms_key.evidence","type":"aws_kms_key","mode":"managed","change":{"actions":["create"],"after":key}},{"address":"aws_kms_key.index","type":"aws_kms_key","mode":"managed","change":{"actions":["create"],"after":index_key}}]}
    v := terraform.key_deny with input as p
    count(v) == 0
}
test_kms_phase_extra_resource_denied if {
    p := {"errored":false,"resource_changes":[{"address":"aws_kms_key.evidence","type":"aws_kms_key","mode":"managed","change":{"actions":["create"],"after":key}},{"address":"aws_iam_user.worker"}]}
    v := terraform.key_deny with input as p
    count(v) > 0
}
test_kms_wildcard_denied if {
    bad := json.patch(baseline,[{"op":"replace","path":"/policies/worker/Statement/3/Resource","value":"*"}])
    v := terraform.iam_deny with input as bad
    "IAM policy violates exact action/resource allowlist" in v
}
test_kms_condition_missing_denied if {
    bad := json.patch(baseline,[{"op":"remove","path":"/policies/worker/Statement/3/Condition"}])
    v := terraform.iam_deny with input as bad
    "IAM policy violates exact action/resource allowlist" in v
}
test_api_kms_denied if {
    bad := json.patch(baseline,[{"op":"add","path":"/policies/api/Statement/-","value":worker.Statement[3]}])
    v := terraform.iam_deny with input as bad
    "IAM policy violates exact action/resource allowlist" in v
}
test_wrong_encryption_key_denied if {
    bad := json.patch(baseline,[{"op":"replace","path":"/encryption/rule/0/apply_server_side_encryption_by_default/0/kms_master_key_id","value":"wrong"}])
    v := terraform.iam_deny with input as bad
    "KMS key or encryption state invalid" in v
}

test_index_same_key_denied if {
    bad := json.patch(baseline,[{"op":"replace","path":"/index_key/arn","value":key_arn},{"op":"replace","path":"/index_table/server_side_encryption/0/kms_key_arn","value":key_arn}])
    v := terraform.iam_deny with input as bad
    "DynamoDB dedicated KMS state invalid" in v
}
test_index_disabled_denied if {
    bad := json.patch(baseline,[{"op":"replace","path":"/index_table/server_side_encryption/0/enabled","value":false}])
    v := terraform.iam_deny with input as bad
    "DynamoDB dedicated KMS state invalid" in v
}
test_index_missing_denied if {
    bad := json.patch(baseline,[{"op":"remove","path":"/index_table/server_side_encryption"}])
    v := terraform.iam_deny with input as bad
    "DynamoDB dedicated KMS state invalid" in v
}
test_index_wrong_key_denied if {
    bad := json.patch(baseline,[{"op":"replace","path":"/index_table/server_side_encryption/0/kms_key_arn","value":"wrong"}])
    v := terraform.iam_deny with input as bad
    "DynamoDB dedicated KMS state invalid" in v
}
test_index_pitr_disabled_denied if {
    bad := json.patch(baseline,[{"op":"replace","path":"/index_table/point_in_time_recovery/0/enabled","value":false}])
    v := terraform.iam_deny with input as bad
    "DynamoDB dedicated KMS state invalid" in v
}


test_index_kms_permission_missing_denied if {
    bad := json.patch(baseline,[{"op":"remove","path":"/policies/worker/Statement/4"}])
    v := terraform.iam_deny with input as bad
    "IAM policy violates exact action/resource allowlist" in v
}
test_evidence_kms_permission_missing_denied if {
    bad := json.patch(baseline,[{"op":"remove","path":"/policies/worker/Statement/3"}])
    v := terraform.iam_deny with input as bad
    "IAM policy violates exact action/resource allowlist" in v
}
test_index_kms_wrong_service_denied if {
    bad := json.patch(baseline,[{"op":"replace","path":"/policies/worker/Statement/4/Condition/StringEquals/kms:ViaService","value":"s3.us-east-1.amazonaws.com"}])
    v := terraform.iam_deny with input as bad
    "IAM policy violates exact action/resource allowlist" in v
}
test_index_kms_wrong_context_denied if {
    bad := json.patch(baseline,[{"op":"replace","path":"/policies/worker/Statement/4/Condition/StringEquals/kms:EncryptionContext:aws:dynamodb:tableName","value":"other-table"}])
    v := terraform.iam_deny with input as bad
    "IAM policy violates exact action/resource allowlist" in v
}
test_index_kms_wrong_key_denied if {
    bad := json.patch(baseline,[{"op":"replace","path":"/policies/worker/Statement/4/Resource","value":key_arn}])
    v := terraform.iam_deny with input as bad
    "IAM policy violates exact action/resource allowlist" in v
}
test_index_kms_admin_denied if {
    bad := json.patch(baseline,[{"op":"add","path":"/policies/worker/Statement/4/Action/-","value":"kms:CreateGrant"}])
    v := terraform.iam_deny with input as bad
    "IAM policy violates exact action/resource allowlist" in v
}
test_index_kms_api_denied if {
    bad := json.patch(baseline,[{"op":"add","path":"/policies/api/Statement/-","value":worker.Statement[4]}])
    v := terraform.iam_deny with input as bad
    "IAM policy violates exact action/resource allowlist" in v
}

logging_fixture := {"aws_s3_bucket.access_logs":{"bucket":"sentinel-access-logs"},"aws_s3_bucket_public_access_block.access_logs":{"bucket":"sentinel-access-logs","block_public_acls":true,"block_public_policy":true,"ignore_public_acls":true,"restrict_public_buckets":true},"aws_s3_bucket_server_side_encryption_configuration.access_logs":{"bucket":"sentinel-access-logs","rule":[{"bucket_key_enabled":false,"apply_server_side_encryption_by_default":[{"sse_algorithm":"AES256","kms_master_key_id":""}]}]},"aws_s3_bucket_versioning.access_logs":{"bucket":"sentinel-access-logs","versioning_configuration":[{"status":"Enabled"}]},"aws_s3_bucket_policy.access_logs":{"bucket":"sentinel-access-logs","policy":json.marshal(terraform.log_policy)},"aws_s3_bucket_logging.evidence":{"bucket":"sentinel-evidence","target_bucket":"sentinel-access-logs","target_prefix":"access/evidence/","target_grant":[]}}
test_logging_valid if {
    terraform.valid_logging(logging_fixture)
}
test_logging_plan_allowed if {
    plan := {"resource_changes":[{"address":a,"change":{"after":v}} | some a,v in logging_fixture]}
    violations := terraform.deny with input as plan
    not "S3 access logging configuration invalid" in violations
}
test_logging_missing_denied if {
    bad := json.patch(logging_fixture, [{"op":"remove","path":"/aws_s3_bucket_logging.evidence"}])
    not terraform.valid_logging(bad)
    violations := terraform.iam_deny with input as json.patch(baseline, [{"op":"replace","path":"/logging","value":bad}])
    "S3 access logging state invalid" in violations
}
test_logging_recursive_denied if {
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_logging.evidence/bucket","value":"sentinel-access-logs"}])
    not terraform.valid_logging(bad)
    violations := terraform.iam_deny with input as json.patch(baseline, [{"op":"replace","path":"/logging","value":bad}])
    "S3 access logging state invalid" in violations
}
test_logging_wrong_target_denied if {
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_logging.evidence/target_bucket","value":"sentinel-evidence"}])
    not terraform.valid_logging(bad)
    violations := terraform.iam_deny with input as json.patch(baseline, [{"op":"replace","path":"/logging","value":bad}])
    "S3 access logging state invalid" in violations
}
test_logging_wrong_prefix_denied if {
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_logging.evidence/target_prefix","value":""}])
    not terraform.valid_logging(bad)
    violations := terraform.iam_deny with input as json.patch(baseline, [{"op":"replace","path":"/logging","value":bad}])
    "S3 access logging state invalid" in violations
}
test_logging_public_denied if {
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_public_access_block.access_logs/block_public_policy","value":false}])
    not terraform.valid_logging(bad)
    violations := terraform.iam_deny with input as json.patch(baseline, [{"op":"replace","path":"/logging","value":bad}])
    "S3 access logging state invalid" in violations
}
test_logging_wrong_sse_denied if {
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_server_side_encryption_configuration.access_logs/rule/0/apply_server_side_encryption_by_default/0/sse_algorithm","value":"aws:kms"}])
    not terraform.valid_logging(bad)
    violations := terraform.iam_deny with input as json.patch(baseline, [{"op":"replace","path":"/logging","value":bad}])
    "S3 access logging state invalid" in violations
}
test_logging_grants_denied if {
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_logging.evidence/target_grant","value":[{"permission":"FULL_CONTROL"}]}])
    not terraform.valid_logging(bad)
    violations := terraform.iam_deny with input as json.patch(baseline, [{"op":"replace","path":"/logging","value":bad}])
    "S3 access logging state invalid" in violations
}
test_logging_versioning_denied if {
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_versioning.access_logs/versioning_configuration/0/status","value":"Suspended"}])
    not terraform.valid_logging(bad)
    violations := terraform.iam_deny with input as json.patch(baseline, [{"op":"replace","path":"/logging","value":bad}])
    "S3 access logging state invalid" in violations
}
test_logging_policy_principal_denied if {
    p := json.patch(terraform.log_policy, [{"op":"replace","path":"/Statement/0/Principal","value":"*"}])
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_policy.access_logs/policy","value":json.marshal(p)}])
    not terraform.valid_logging(bad)
}
test_logging_policy_action_denied if {
    p := json.patch(terraform.log_policy, [{"op":"replace","path":"/Statement/0/Action","value":"s3:*"}])
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_policy.access_logs/policy","value":json.marshal(p)}])
    not terraform.valid_logging(bad)
}
test_logging_policy_resource_denied if {
    p := json.patch(terraform.log_policy, [{"op":"replace","path":"/Statement/0/Resource","value":"*"}])
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_policy.access_logs/policy","value":json.marshal(p)}])
    not terraform.valid_logging(bad)
}
test_logging_policy_source_denied if {
    p := json.patch(terraform.log_policy, [{"op":"remove","path":"/Statement/0/Condition/ArnLike"}])
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_policy.access_logs/policy","value":json.marshal(p)}])
    not terraform.valid_logging(bad)
}
test_logging_policy_account_denied if {
    p := json.patch(terraform.log_policy, [{"op":"replace","path":"/Statement/0/Condition/StringEquals/aws:SourceAccount","value":"111111111111"}])
    bad := json.patch(logging_fixture, [{"op":"replace","path":"/aws_s3_bucket_policy.access_logs/policy","value":json.marshal(p)}])
    not terraform.valid_logging(bad)
}

# object.union recursively merges nested objects and can restore deleted keys.
# Use JSON Patch replacement to exercise the exact invalid state.
test_logging_state_field_missing_denied if {
    bad := json.patch(baseline, [{"op":"remove","path":"/logging"}])
    violations := terraform.iam_deny with input as bad
    "S3 access logging state invalid" in violations
}
test_logging_state_null_denied if {
    bad := json.patch(baseline, [{"op":"replace","path":"/logging","value":null}])
    violations := terraform.iam_deny with input as bad
    "S3 access logging state invalid" in violations
}
test_logging_plan_missing_denied if {
    bad := json.patch(logging_fixture, [{"op":"remove","path":"/aws_s3_bucket_logging.evidence"}])
    plan := {"resource_changes":[{"address":a,"change":{"after":v}} | some a,v in bad]}
    violations := terraform.deny with input as plan
    "S3 access logging configuration invalid" in violations
}
