FROM hashicorp/terraform:1.17.3
RUN apk upgrade --no-cache
WORKDIR /infra
COPY main.tf .
RUN terraform init -backend=false -input=false
# Default to an unprivileged numeric identity; runtime can match host mount owner.
USER 10001:10001
