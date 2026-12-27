FROM hashicorp/terraform:1.17.3
RUN apk upgrade --no-cache
WORKDIR /infra
COPY main.tf .
RUN terraform init -backend=false -input=false
