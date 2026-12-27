package terraform_test
import rego.v1
import data.terraform

api := {"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":["sqs:SendMessage"],"Resource":"arn:aws:sqs:us-east-1:000000000000:sentinel-events"}]}
worker := {"Version":"2012-10-17","Statement":[
    {"Effect":"Allow","Action":["sqs:ReceiveMessage","sqs:DeleteMessage","sqs:ChangeMessageVisibility"],"Resource":"arn:aws:sqs:us-east-1:000000000000:sentinel-events"},
    {"Effect":"Allow","Action":["s3:PutObject","s3:GetObject"],"Resource":"arn:aws:s3:::sentinel-evidence/evidence/v1/*"},
    {"Effect":"Allow","Action":["dynamodb:GetItem","dynamodb:PutItem","dynamodb:UpdateItem"],"Resource":"arn:aws:dynamodb:us-east-1:000000000000:table/sentinel-index"}
]}
baseline := {"policies":{"api":api,"worker":worker}}

test_iam_baseline if {
    violations := terraform.iam_deny with input as baseline
    count(violations) == 0
}
test_iam_wildcard_denied if {
    bad := object.union(api, {"Statement":[{"Effect":"Allow","Action":"sqs:*","Resource":"*"}]})
    violations := terraform.iam_deny with input as {"policies":{"api":bad,"worker":worker}}
    count(violations) > 0
}
test_iam_wrong_resource_denied if {
    bad := object.union(api, {"Statement":[{"Effect":"Allow","Action":"sqs:SendMessage","Resource":"*"}]})
    violations := terraform.iam_deny with input as {"policies":{"api":bad,"worker":worker}}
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
    {"address": "aws_iam_group_membership.worker", "change": {"after": {"group": "sentinel-worker-runtime", "users": ["sentinel-worker"]}}}
]}
test_known_plan_iam_allowed if {
    violations := terraform.deny with input as planned_iam
    not "IAM plan policy or user binding violates allowlist" in violations
}
test_unknown_plan_iam_denied if {
    bad := {"resource_changes": [{"address": "aws_iam_group_policy.api", "change": {"after": {"group": "sentinel-api-runtime"}}}, planned_iam.resource_changes[1], planned_iam.resource_changes[2], planned_iam.resource_changes[3]]}
    violations := terraform.deny with input as bad
    "IAM plan policy or user binding violates allowlist" in violations
}
test_wrong_plan_user_denied if {
    bad := {"resource_changes": [{"address": "aws_iam_group_policy.api", "change": {"after": {"policy": json.marshal(api), "group": "sentinel-worker-runtime"}}}, planned_iam.resource_changes[1], planned_iam.resource_changes[2], planned_iam.resource_changes[3]]}
    violations := terraform.deny with input as bad
    "IAM plan policy or user binding violates allowlist" in violations
}
test_wildcard_plan_policy_denied if {
    bad_policy := object.union(api, {"Statement": [{"Effect": "Allow", "Action": "sqs:*", "Resource": "*"}]})
    bad := {"resource_changes": [{"address": "aws_iam_group_policy.api", "change": {"after": {"policy": json.marshal(bad_policy), "group": "sentinel-api-runtime"}}}, planned_iam.resource_changes[1], planned_iam.resource_changes[2], planned_iam.resource_changes[3]]}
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
