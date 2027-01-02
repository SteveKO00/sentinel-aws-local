#!/bin/sh
# Runs inside the pristine family image with a read-only input and no network.
set -eu
umask 077
test "$(id -u)" -ne 0
test "$(ls /sys/class/net)" = lo
test "$(apk --print-arch)" = x86_64
test "$(apk --version)" = "apk-tools $2, compiled for x86_64."
test "$(cat /etc/apk/repositories)" = "$(printf '%s/main\n%s/community' "$3" "$3")"
cd /input
before=$(sha256sum /lib/apk/db/installed)
mkdir /tmp/trust /tmp/empty
signer=alpine-devel@lists.alpinelinux.org-6165ee59.rsa.pub
echo "207e4696d3c05f7cb05966aee557307151f1f00217af4143c1bcaf33b8df733f  /etc/apk/keys/$signer" | sha256sum -c - >&2
cp "/etc/apk/keys/$signer" /tmp/trust/

verify() {
  result=$(apk --no-network --keys-dir /tmp/trust verify "$1")
  test "$result" = "$1: OK"
}
reject_untrusted() {
  status=0
  result=$(apk --no-network --keys-dir /tmp/empty verify "$1" 2>&1) || status=$?
  test "$status" = 1
  test "$result" = "$1: UNTRUSTED signature"
}

case "$1" in
  signer)
    cat "/tmp/trust/$signer"
    ;;
  indexes)
    for index in main.tar.gz community.tar.gz; do
      verify "$index"
      reject_untrusted "$index"
    done
    cat /lib/apk/db/installed
    ;;
  packages)
    for file in ./*.apk; do
      verify "$file"
      # Read the package's native identity into an isolated temporary index.
      # This output is compared with the signed CDN index. It supplies no trust.
      apk --no-network --keys-dir /tmp/trust index -o /tmp/local.tar.gz "$file" >&2
      printf 'FILE:%s\n' "${file#./}"
      tar -Oxzf /tmp/local.tar.gz APKINDEX
    done
    reject_untrusted "$4"
    status=0
    result=$(apk --no-network --keys-dir /tmp/trust verify changed.bin 2>&1) || status=$?
    test "$status" = 1
    test "$result" = "changed.bin: v2 package integrity error"
    ;;
  *) exit 2 ;;
esac
test "$before" = "$(sha256sum /lib/apk/db/installed)"
