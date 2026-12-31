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
# CI verifies the actual signed RPM version before creating any resources.
if [ -n "${SENTINEL_EXPECTED_EMULATOR_VERSION:-}" ]; then
  test "${GITHUB_ACTIONS:-}" = true
  mkdir -p "$RUNNER_TEMP/evidence"
  status=0
  sh scripts/verify-emulator-version.sh "$SENTINEL_EXPECTED_EMULATOR_VERSION" > "$RUNNER_TEMP/evidence/emulator-identity.txt" || status=$?
  cat "$RUNNER_TEMP/evidence/emulator-identity.txt"
  test "$status" -eq 0
fi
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
if test -n "${SENTINEL_OPA:-}"; then
  sh scripts/policy-apply.sh
else
  docker compose run --rm --user "$runtime_user" terraform apply -input=false -auto-approve -state=/runtime/terraform.tfstate
fi
docker compose run --rm --user "$runtime_user" bootstrap python /tests/bootstrap.py
docker compose up -d ingestion-api evidence-worker
# Docker internal bridges intentionally do not publish ports. Keep egress isolation;
# a host-only TCP relay sends encrypted bytes directly to the API on the bridge.
test "$(docker network inspect --format '{{.Internal}}' sentinel-local_isolated)" = true
bridge_ip="$(docker inspect --format '{{(index .NetworkSettings.Networks "sentinel-local_isolated").IPAddress}}' "$(docker compose ps -q aws-emulator)")"
test ! -e .local/ingress.pid
nohup python3 "$PWD/scripts/loopback-forward.py" "$bridge_ip" > .local/ingress.log 2>&1 &
relay_pid=$!
i=0
until test -s .local/ingress.pid; do
  kill -0 "$relay_pid"
  i=$((i+1)); test "$i" -lt 10; sleep 1
done
test "$(cat .local/ingress.pid)" = "$relay_pid"
