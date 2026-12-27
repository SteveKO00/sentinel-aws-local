#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
docker compose --profile tools down --remove-orphans
# Emulator memory and local state are intentionally disposable.
rm -f .local/api.env .local/worker.env .local/provision.env .local/ca.pem .local/emulator.credentials .local/terraform.tfstate .local/terraform.tfstate.backup .local/runtime.json
rm -f .local/api.crt .local-tls/api.key
