#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
# Match bind-mount ownership; never loosen permissions or disable state locking.
runtime_user="$(id -u):$(id -g)"
test "$(id -u)" -ne 0
export SENTINEL_RUNTIME_USER="$runtime_user"
mkdir -p .local .local-tls
chmod 700 .local-tls
# One-run self-signed ingress identity, never shared with other containers.
openssl req -x509 -newkey rsa:2048 -sha256 -nodes -days 1 \
  -subj /CN=localhost \
  -addext 'subjectAltName=IP:127.0.0.1,DNS:localhost' \
  -addext 'basicConstraints=critical,CA:FALSE' \
  -addext 'keyUsage=critical,digitalSignature,keyEncipherment' \
  -addext 'extendedKeyUsage=serverAuth' \
  -keyout .local-tls/api.key -out .local/api.crt >/dev/null
chmod 600 .local-tls/api.key
chmod 644 .local/api.crt
# Empty placeholders allow Compose to resolve the model before provisioning.
touch .local/api.env .local/worker.env .local/provision.env .local/ca.pem
docker compose --profile tools build
docker compose up -d aws-emulator
i=0
until docker compose exec -T aws-emulator test -s /home/emulator/.aws/emulator/9297/emulator_credentials; do
  i=$((i+1)); test "$i" -lt 60; sleep 1
done
docker compose cp aws-emulator:/home/emulator/.aws/emulator/9297/ca.pem .local/ca.pem
chmod 644 .local/ca.pem
docker compose exec -T aws-emulator cat /home/emulator/.aws/emulator/9297/emulator_credentials > .local/emulator.credentials
python3 scripts/runtime-env.py
docker compose run --rm terraform fmt -check -diff
docker compose run --rm terraform validate
docker compose run --rm --user "$runtime_user" terraform apply -input=false -auto-approve -state=/runtime/terraform.tfstate
docker compose run --rm --user "$runtime_user" bootstrap python /tests/bootstrap.py
docker compose up -d ingestion-api evidence-worker
