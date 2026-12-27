FROM hashicorp/terraform:1.17.3@sha256:6d6999dfef9c3b8c2e2b34bd13cd8c5f856b17565933d505c62add4893891a0f
RUN apk upgrade --no-cache
WORKDIR /infra
COPY main.tf .
RUN terraform init -backend=false -input=false
# Default to an unprivileged numeric identity; runtime can match host mount owner.
USER 10001:10001
# One-shot CLI: verify the binary and initialized provider inventory, not a daemon.
HEALTHCHECK --interval=30s --timeout=10s --retries=3 CMD terraform version >/dev/null && terraform validate -no-color >/dev/null
