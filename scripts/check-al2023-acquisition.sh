#!/bin/sh
# CI-only acquisition experiment. Raw vendor packages never become public assets.
set -eu
umask 077
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" -ne 0
cd "$(dirname "$0")/.."
base='public.ecr.aws/amazonlinux/amazonlinux:2023@sha256:9e9af0f7601231ecd771b27e649d6a6e857f3b527d269950c648cc5eaf4cfa1f'
evidence="${RUNNER_TEMP:?}/al2023-evidence"
work=$(mktemp -d "$RUNNER_TEMP/al2023-acquisition.XXXXXXXX")
trap 'rm -rf "$work"' EXIT HUP INT TERM
# Native libdnf opens its logfile while building the sack; create private parents first.
mkdir -p "$evidence" "$work/evidence" "$work/cache" "$work/persist" "$work/logs"
docker pull --platform linux/amd64 "$base"
test "$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$base")" = linux/amd64
printf 'source_commit=%s\nbase_reference=%s\nbase_image_id=%s\n' \
  "$(git rev-parse HEAD)" "$base" "$(docker image inspect --format '{{.Id}}' "$base")" > "$evidence/identity.txt"
run_isolated() {
  docker run --rm --platform linux/amd64 --user "$(id -u):$(id -g)" \
    --read-only --cap-drop ALL --security-opt no-new-privileges \
    --pids-limit 128 --memory 2g --cpus 2 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,size=128m \
    --tmpfs /var/tmp:rw,nosuid,nodev,noexec,size=128m \
    -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONNOUSERSITE=1 \
    -v "$PWD/scripts/al2023-observed-transaction.json:/observation.json:ro" \
    --entrypoint /usr/bin/python3 "$@"
}
status=0
run_isolated \
  -e SENTINEL_OS_ACQUISITION=1 -e AWS_EC2_METADATA_DISABLED=true \
  -v "$PWD/scripts/al2023_acquisition.py:/collector.py:ro" \
  -v "$work:/work" "$base" \
  /collector.py /observation.json /work /work/evidence/acquisition.json || status=$?
# Only the collector's sanitized report is uploaded, never packages/keydb/raw logs.
if test -f "$work/evidence/acquisition.json"; then
  cp "$work/evidence/acquisition.json" "$evidence/acquisition.json"
fi
test "$status" -eq 0 || exit "$status"

# The second invocation sees only the CAS and its two control files.
offline_bundle() {
  run_isolated --network none \
    -v "$PWD/scripts/al2023_bundle.py:/checks/al2023_bundle.py:ro" \
    -v "$PWD/scripts/al2023_acquisition.py:/checks/al2023_acquisition.py:ro" \
    -v "$PWD/scripts/os_package_manifest.py:/checks/os_package_manifest.py:ro" \
    -v "$PWD/scripts/os_package_cas.py:/checks/os_package_cas.py:ro" \
    -v "$2:/work" "$base" /checks/al2023_bundle.py "$1"
}
offline_bundle prepare "$work"
offline_bundle verify "$work/cold"
cp "$work/cold/bundle-evidence.json" "$evidence/bundle-evidence.json"
