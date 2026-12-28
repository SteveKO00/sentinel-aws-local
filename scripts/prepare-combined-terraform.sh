#!/bin/sh
# CI-only, rebuild both independently verified releases before starting emulator.
set -eu
test "${GITHUB_ACTIONS:-}" = true
test "$(go env GOVERSION)" = go1.27.5
root="$(cd "$(dirname "$0")/.." && pwd)"
out="${RUNNER_TEMP:?}/evidence/terraform-rebuild"
work="$(mktemp -d "${RUNNER_TEMP}/terraform-source.XXXXXXXX")"
dest="$root/infra/terraform/environments/local/.combined"
test ! -e "$dest"
mkdir -p "$out/core" "$out/provider" "$dest"
build_one() {
  component="$1"
  repository="$2"
  tag="$3"
  revision="$4"
  src="$work/$component"
  git init -q "$src"
  git -C "$src" remote add origin "https://github.com/$repository.git"
  git -C "$src" fetch --depth=1 origin "refs/tags/$tag:refs/tags/$tag"
  git -C "$src" checkout --detach "$revision"
  test "$(git -C "$src" rev-parse "refs/tags/$tag^{commit}")" = "$revision"
  sh "$root/scripts/build-terraform-candidate.sh" "$component" "$src" "$out/$component"
}
build_one core hashicorp/terraform v1.17.3 ae1d170d0a48b0b5f70666c43d6d190c9ca49b55
# Reclaim compiler cache before the much larger provider build on hosted runners.
go clean -cache
build_one provider hashicorp/terraform-provider-aws v6.22.0 4ffb84dcf85055333c1875a998300659d760730c
(cd "$out/core" && sha256sum -c binary.sha256)
(cd "$out/provider" && sha256sum -c binary.sha256)
install -m 0755 "$out/core/terraform" "$dest/terraform"
install -m 0755 "$out/provider/terraform-provider-aws_v6.22.0" "$dest/terraform-provider-aws_v6.22.0"
printf '%s  /bin/terraform\n' "$(cut -d ' ' -f 1 "$out/core/binary.sha256")" > "$dest/runtime-binaries.sha256"
printf '%s  /candidate-mirror/registry.terraform.io/hashicorp/aws/6.22.0/linux_amd64/terraform-provider-aws_v6.22.0\n' "$(cut -d ' ' -f 1 "$out/provider/binary.sha256")" >> "$dest/runtime-binaries.sha256"
cp "$dest/runtime-binaries.sha256" "$out/runtime-binaries.sha256.txt"
# Artifact evidence keeps metadata, not the large binaries.
rm "$out/core/terraform" "$out/provider/terraform-provider-aws_v6.22.0"
