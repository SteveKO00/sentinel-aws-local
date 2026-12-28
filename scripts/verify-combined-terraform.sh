#!/bin/sh
# Compare the built image's actual executable paths with independent source build hashes.
set -eu
root="$(cd "$(dirname "$0")/.." && pwd)"
manifest="$root/infra/terraform/environments/local/.combined/runtime-binaries.sha256"
core="$(sed -n '1s/  .*//p' "$manifest")"
provider="$(sed -n '2s/  .*//p' "$manifest")"
docker run --rm --network none --entrypoint sh sentinel-local-terraform -ec '
  test "$(id -u)" -ne 0
  test "$(command -v terraform)" = /bin/terraform
  test "$(sha256sum /bin/terraform | cut -d " " -f 1)" = "$1"
  set -- "$1" "$2" /infra/.terraform/providers/registry.terraform.io/hashicorp/aws/6.22.0/linux_amd64/terraform-provider-aws*
  test "$#" = 3
  test -x "$3"
  test "$(sha256sum "$3" | cut -d " " -f 1)" = "$2"
  test "$(find /infra /candidate-mirror -type f -name "terraform-provider-aws*" | wc -l)" -eq 1
  sha256sum /bin/terraform "$3"
' sh "$core" "$provider"
