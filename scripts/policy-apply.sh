#!/bin/sh
# Called only on the isolated, freshly provisioned local runtime.
set -eu
umask 077
test -x "${SENTINEL_OPA:?OPA binary required}"
runtime_user="$(id -u):$(id -g)"
docker compose run --rm --user "$runtime_user" terraform plan -input=false -state=/runtime/terraform.tfstate -out=/runtime/security.tfplan
docker compose run --rm --user "$runtime_user" terraform show -json /runtime/security.tfplan > .local/security-plan.json
"$SENTINEL_OPA" eval --fail-defined --format discard --data policies/opa/terraform.rego --input .local/security-plan.json 'data.terraform.deny[_]'
docker compose run --rm --user "$runtime_user" terraform apply -input=false -state=/runtime/terraform.tfstate /runtime/security.tfplan
python3 scripts/extract-iam-policy.py .local/terraform.tfstate > .local/security-iam.json
"$SENTINEL_OPA" eval --fail-defined --format discard --data policies/opa/terraform.rego --input .local/security-iam.json 'data.terraform.iam_deny[_]'
rm -f .local/security.tfplan .local/security-plan.json .local/security-iam.json
