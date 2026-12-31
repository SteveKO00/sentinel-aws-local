#!/bin/sh
# Verify the installed RPM in the running emulator before provisioning.
set -eu
expected=${1:?expected emulator version required}
case "$expected" in
  1.0.1400|1.0.1529) ;;
  *) echo 'Unapproved emulator version' >&2; exit 1 ;;
esac
container=$(docker compose ps -q aws-emulator)
test -n "$container"
test "$(docker inspect --format '{{.State.Running}}' "$container")" = true
image=$(docker inspect --format '{{.Image}}' "$container")
printf '%s\n' "$image" | grep -Eq '^sha256:[0-9a-f]{64}$'
actual=$(docker exec "$container" rpm -q --qf '%{VERSION}\n' aws-emulator)
printf 'commit=%s\nexpected_version=%s\ninstalled_version=%s\nimage_id=%s\n' "$(git rev-parse HEAD)" "$expected" "$actual" "$image"
test "$actual" = "$expected"
docker exec "$container" sh -ec 'test "$(id -u)" -ne 0; sha256sum "$(command -v aws-emulator)"'
