#!/bin/sh
# Destructive check for a freshly provisioned, disposable CI/local runtime ONLY.
set -eu
cd "$(dirname "$0")/.."
umask 077
runtime_user="$(id -u):$(id -g)"
test "$(id -u)" -ne 0
docker compose stop ingestion-api evidence-worker
docker compose restart aws-emulator
# The emulator may rotate its run CA and credentials on restart.
# Re-read them before every bounded readiness attempt; never print credential files.
i=0
while :; do
  if docker compose cp aws-emulator:/home/emulator/.aws/emulator/9297/ca.pem .local/ca.pem &&
     docker compose exec -T aws-emulator cat /home/emulator/.aws/emulator/9297/emulator_credentials > .local/emulator.credentials &&
     python3 scripts/runtime-env.py &&
     docker compose run --rm --user "$runtime_user" integration python /tests/check_restart.py; then
    break
  fi
  i=$((i+1))
  test "$i" -lt 3
  sleep 2
done
# State on disk is now stale. Do not reuse; call local-down.sh.
