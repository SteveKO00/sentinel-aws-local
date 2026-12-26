FROM hashicorp/terraform:1.12.2
WORKDIR /infra
COPY main.tf .
RUN terraform init -backend=false -input=false
