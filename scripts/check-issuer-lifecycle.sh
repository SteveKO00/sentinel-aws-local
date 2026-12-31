#!/bin/sh
# Run the original STS probe, then hand each issuer to a distinct one-shot container.
set -eu
umask 077
test "${SENTINEL_DISPOSABLE_CI:-}" = 1
test "$(id -u)" -ne 0
test "$(stat -f -c %T /dev/shm)" = tmpfs
dir="$(mktemp -d /dev/shm/sentinel-issuers.XXXXXXXX)"
cleanup() {
  if test -f "$dir/api" || test -f "$dir/worker"; then
    if test "$revoked" != yes; then
      revoke_sources >/dev/null || echo "Issuer cleanup incomplete" >&2
    fi
  fi
  rm -f "$dir/api" "$dir/worker"
  rmdir "$dir"
}
revoked=no
revoke_sources() {
  docker compose run --rm --user "$uid_gid" -e SENTINEL_DISPOSABLE_CI \
    -v "$dir:/handoff:ro" integration python /tests/probe_issuer_lifecycle.py revoke both
}
trap cleanup EXIT
trap 'exit 1' INT TERM HUP
uid_gid="$(id -u):$(id -g)"
out="$RUNNER_TEMP/evidence"
mkdir -p "$out"
status=0
docker compose run --rm --user "$uid_gid" -e SENTINEL_DISPOSABLE_CI \
  -e SENTINEL_HANDOFF=1 -v "$dir:/handoff:rw" integration python /tests/probe_sts_roles.py \
  > "$out/sts-roles.json" || status=$?
cat "$out/sts-roles.json"
test "$status" -eq 0 || exit "$status"
test -s "$dir/api" && test -s "$dir/worker" || exit 1
emulator="$(docker compose ps -q aws-emulator)"
test -n "$emulator"
test "$(docker network inspect --format '{{.Internal}}' sentinel-local_isolated)" = true
run_isolated() {
  docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges \
    --network "container:$emulator" --user "$uid_gid" \
    --mount "type=bind,src=$PWD/.local/ca.pem,dst=/runtime/ca.pem,readonly" \
    --mount "type=bind,src=$dir/$2,dst=/handoff/$2,readonly" \
    -e SENTINEL_DISPOSABLE_CI -e AWS_CA_BUNDLE=/runtime/ca.pem \
    -e AWS_EC2_METADATA_DISABLED=true -e AWS_DISABLE_HOST_PREFIX_INJECTION=true \
    sentinel-local-integration python /tests/probe_issuer_lifecycle.py "$1" "$2"
}
report="$out/issuer-lifecycle.jsonl"
: > "$report"
for kind in api worker; do
  run_isolated refresh "$kind" >> "$report" || status=1
done
# Always attempt revocation even if one isolated client failed.
if revoke_sources >> "$report"; then
  revoked=yes
else
  status=1
fi
for kind in api worker; do
  run_isolated revoked "$kind" >> "$report" || status=1
done
cat "$report"
test "$status" -eq 0 && test "$(wc -l < "$report")" -eq 5
