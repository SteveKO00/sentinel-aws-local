#!/bin/sh
# Candidate only: build from an immutable upstream commit, with public checksum DB.
set -eu
test "$(go env GOVERSION)" = go1.27.5
export GOTOOLCHAIN=local GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org
export GOPRIVATE= GONOSUMDB= GONOPROXY= CGO_ENABLED=0 GOOS=linux GOARCH=amd64
export GOMAXPROCS=2
candidate="$1"
source_dir="$2"
output_dir="$3"
mkdir -p "$output_dir"
cd "$source_dir"
# Retain source/toolchain evidence even if module resolution fails.
git rev-parse HEAD > "$output_dir/upstream-commit.txt"
go version > "$output_dir/toolchain.txt"
case "$candidate" in
  core)
    test "$(git rev-parse HEAD)" = ae1d170d0a48b0b5f70666c43d6d190c9ca49b55
    test "$(git rev-parse refs/tags/v1.17.3^{commit})" = "$(git rev-parse HEAD)"
    printf "%s\n" v1.17.3 > "$output_dir/upstream-tag.txt"
    go get golang.org/x/net@v0.64.0 golang.org/x/crypto@v0.60.0 golang.org/x/text@v0.44.0
    binary=terraform
    ldflags="-X github.com/hashicorp/terraform/version.dev=no"
    trimpath=-trimpath
    ;;
  provider)
    test "$(git rev-parse HEAD)" = 4ffb84dcf85055333c1875a998300659d760730c
    test "$(git rev-parse refs/tags/v6.22.0^{commit})" = "$(git rev-parse HEAD)"
    printf "%s\n" v6.22.0 > "$output_dir/upstream-tag.txt"
    go get golang.org/x/net@v0.64.0 golang.org/x/crypto@v0.60.0 golang.org/x/mod@v0.42.0 golang.org/x/text@v0.44.0 google.golang.org/grpc@v1.83.2 go.opentelemetry.io/otel@v1.44.0
    binary=terraform-provider-aws_v6.22.0
    # Preserve the provider's actual release identity, using a conventional
    # linker symbol understood by the scanner. Keep the dirty VCS metadata.
    python3 - <<'PY'
from pathlib import Path
p = Path("version/version.go")
s = p.read_text()
old = 'var ProviderVersion = "dev"'
assert s.count(old) == 1
p.write_text(s.replace(old, '// Version is the base upstream release, set by the local rebuild linker.\nvar Version = "dev"\n\n// ProviderVersion preserves the upstream runtime version API.\nvar ProviderVersion = Version'))
PY
    ldflags="-X github.com/hashicorp/terraform-provider-aws/version.Version=6.22.0"
    # Go omits linker flags from build info under -trimpath. This candidate
    # deliberately keeps the actual flags; no secret is passed via ldflags.
    trimpath=
    cat > version/sentinel_attribution_test.go <<'EOF'
package version

import "testing"

func TestSentinelReleaseVersion(t *testing.T) {
    if Version != "6.22.0" || ProviderVersion != Version {
        t.Fatal("provider release identity mismatch")
    }
}
EOF
    go test -ldflags "$ldflags" ./version
    cp version/sentinel_attribution_test.go "$output_dir/version-test.txt"
    rm version/sentinel_attribution_test.go

    ;;
  *) exit 2 ;;
esac
go mod download
go mod verify
go build -p 2 -mod=readonly $trimpath -ldflags "$ldflags" -o "$output_dir/$binary" .
go mod verify
git rev-parse HEAD > "$output_dir/upstream-commit.txt"
git diff -- go.mod go.sum > "$output_dir/dependency.patch"
git diff -- version/version.go > "$output_dir/version-attribution.patch"
cp go.mod go.sum "$output_dir/"
go version -m "$output_dir/$binary" > "$output_dir/build-info.txt"
if [ "$candidate" = provider ]; then
  grep -F -- "github.com/hashicorp/terraform-provider-aws/version.Version=6.22.0" "$output_dir/build-info.txt"
  grep -F "vcs.modified=true" "$output_dir/build-info.txt"
fi
(cd "$output_dir" && sha256sum "$binary" > binary.sha256)
cat "$output_dir/build-info.txt"
