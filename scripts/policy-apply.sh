#!/bin/sh
# Called only on the isolated, freshly provisioned local runtime.
set -eu
umask 077
test -x "${SENTINEL_OPA:?OPA binary required}"
runtime_user="$(id -u):$(id -g)"
# A newly allocated key ARN is unknown until creation. Guard the isolated key
# phase, then validate the full policy with its exact ARN before any IAM apply.
test ! -e .local/terraform.tfstate
docker compose run --rm --user "$runtime_user" terraform plan -input=false -state=/runtime/terraform.tfstate -target=aws_kms_key.evidence -target=aws_kms_key.index -out=/runtime/key.tfplan
docker compose run --rm --user "$runtime_user" terraform show -json /runtime/key.tfplan > .local/security-plan.json
"$SENTINEL_OPA" eval --fail-defined --format discard --data policies/opa/terraform.rego --input .local/security-plan.json 'data.terraform.key_deny[_]'
docker compose run --rm --user "$runtime_user" terraform apply -input=false -state=/runtime/terraform.tfstate /runtime/key.tfplan
rm -f .local/key.tfplan
docker compose run --rm --user "$runtime_user" terraform plan -input=false -state=/runtime/terraform.tfstate -out=/runtime/security.tfplan
docker compose run --rm --user "$runtime_user" terraform show -json /runtime/security.tfplan > .local/security-plan.json
"$SENTINEL_OPA" eval --fail-defined --format discard --data policies/opa/terraform.rego --input .local/security-plan.json 'data.terraform.deny[_]' || {
    # Only fixed policy reason strings, never the plan or state.
    "$SENTINEL_OPA" eval --format pretty --data policies/opa/terraform.rego --input .local/security-plan.json 'data.terraform.deny'
    exit 1
}
docker compose run --rm --user "$runtime_user" terraform apply -input=false -state=/runtime/terraform.tfstate /runtime/security.tfplan
python3 scripts/extract-iam-policy.py .local/terraform.tfstate > .local/security-iam.json
"$SENTINEL_OPA" eval --fail-defined --format discard --data policies/opa/terraform.rego --input .local/security-iam.json 'data.terraform.iam_deny[_]'
rm -f .local/security.tfplan .local/security-plan.json .local/security-iam.json
