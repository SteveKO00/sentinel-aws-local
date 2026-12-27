FROM public.ecr.aws/amazonlinux/amazonlinux:2023@sha256:9e9af0f7601231ecd771b27e649d6a6e857f3b527d269950c648cc5eaf4cfa1f
ARG EMULATOR_VERSION=1.0.1400
RUN dnf install -y --allowerasing gnupg2 && dnf clean all
RUN set -eu;     pkg="aws-emulator-${EMULATOR_VERSION}-1-$(uname -m).rpm";     url="https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/$pkg";     curl -fsSL "$url" -o /tmp/emulator.rpm;     curl -fsSL "$url.sig" -o /tmp/emulator.rpm.sig;     curl -fsSL https://downloads.aws.com/keys/gpg/current.asc -o /tmp/key.asc;     gpg --batch --import /tmp/key.asc;     gpg --batch --with-colons --fingerprint | grep -q '98BCF336A3BE53B734E967C52E5BF49BD940F624';     gpg --batch --status-fd 1 --verify /tmp/emulator.rpm.sig /tmp/emulator.rpm > /tmp/signature.status;     awk '$1 == "[GNUPG:]" && $2 == "VALIDSIG" && $3 == "98BCF336A3BE53B734E967C52E5BF49BD940F624" { valid=1 } END { exit !valid }' /tmp/signature.status;     rpm --import /tmp/key.asc;     rpm --checksig /tmp/emulator.rpm;     rpm -i /tmp/emulator.rpm; rm -rf /tmp/emulator.rpm* /tmp/key.asc /tmp/signature.status /root/.gnupg;     mkdir -p /home/emulator; chown 10001:10001 /home/emulator
USER 10001:10001
ENV HOME=/home/emulator EMULATOR_TELEMETRY=off
ENTRYPOINT ["aws-emulator"]
CMD ["--bind","127.0.0.1","--port","9297","--auth","on","--telemetry","off"]
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 CMD test -s /home/emulator/.aws/emulator/9297/emulator_credentials && test -s /home/emulator/.aws/emulator/9297/ca.pem && timeout 3 bash -c 'exec 3<>/dev/tcp/127.0.0.1/9297'
