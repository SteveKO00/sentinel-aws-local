terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.22.0"
    }
  }
}

provider "aws" {
  region                  = "us-east-1"
  allowed_account_ids     = ["000000000000"]
  skip_metadata_api_check = true
  skip_region_validation  = true
  s3_use_path_style       = true
  endpoints {
    sts      = "https://127.0.0.1:9297"
    iam      = "https://127.0.0.1:9297"
    sqs      = "https://127.0.0.1:9297"
    s3       = "https://127.0.0.1:9297"
    dynamodb = "https://127.0.0.1:9297"
    kms      = "https://127.0.0.1:9297"
  }
}

resource "aws_sqs_queue" "dlq" {
  name                      = "sentinel-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "events" {
  name                       = "sentinel-events"
  visibility_timeout_seconds = 120
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}

resource "aws_s3_bucket" "evidence" {
  bucket = "sentinel-evidence"
}

resource "aws_kms_key" "evidence" {
  description         = "Sentinel evidence encryption"
  enable_key_rotation = true
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = "arn:aws:iam::000000000000:root" }
      Action    = "kms:*"
      Resource  = "*"
    }]
  })
}

resource "aws_s3_bucket_server_side_encryption_configuration" "evidence" {
  bucket = aws_s3_bucket.evidence.id
  rule {
    bucket_key_enabled = false
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.evidence.arn
    }
  }
}

resource "aws_s3_bucket_versioning" "evidence" {
  bucket = aws_s3_bucket.evidence.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "evidence" {
  bucket                  = aws_s3_bucket.evidence.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Dedicated server access log destination. Never enable logging on this bucket.
resource "aws_s3_bucket" "access_logs" {
  bucket = "sentinel-access-logs"
}

resource "aws_s3_bucket_public_access_block" "access_logs" {
  bucket                  = aws_s3_bucket.access_logs.bucket
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "access_logs" {
  bucket = aws_s3_bucket.access_logs.bucket
  rule {
    bucket_key_enabled = false
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "access_logs" {
  bucket = aws_s3_bucket.access_logs.bucket
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_policy" "access_logs" {
  bucket = aws_s3_bucket.access_logs.bucket
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AllowSourceLogDelivery"
      Effect    = "Allow"
      Principal = { Service = "logging.s3.amazonaws.com" }
      Action    = "s3:PutObject"
      Resource  = "arn:aws:s3:::sentinel-access-logs/access/evidence/*"
      Condition = {
        ArnLike      = { "aws:SourceArn" = "arn:aws:s3:::sentinel-evidence" }
        StringEquals = { "aws:SourceAccount" = "000000000000" }
      }
    }]
  })
  depends_on = [aws_s3_bucket_public_access_block.access_logs]
}

resource "aws_s3_bucket_logging" "evidence" {
  bucket        = aws_s3_bucket.evidence.bucket
  target_bucket = aws_s3_bucket.access_logs.bucket
  target_prefix = "access/evidence/"
  depends_on = [
    aws_s3_bucket_policy.access_logs,
    aws_s3_bucket_server_side_encryption_configuration.access_logs,
    aws_s3_bucket_versioning.access_logs
  ]
}

resource "aws_kms_key" "index" {
  description         = "Sentinel index encryption"
  enable_key_rotation = true
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = "arn:aws:iam::000000000000:root" }
      Action    = "kms:*"
      Resource  = "*"
    }]
  })
}

resource "aws_dynamodb_table" "index" {
  name         = "sentinel-index"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "source"
  range_key    = "event_id"

  server_side_encryption {
    enabled     = true
    kms_key_arn = aws_kms_key.index.arn
  }

  point_in_time_recovery {
    enabled = true
  }

  attribute {
    name = "source"
    type = "S"
  }
  attribute {
    name = "event_id"
    type = "S"
  }
}

resource "aws_iam_user" "api" {
  name = "sentinel-ingestion"
}
resource "aws_iam_user" "worker" {
  name = "sentinel-worker"
}
resource "aws_iam_group" "api" {
  name = "sentinel-api-runtime"
}
resource "aws_iam_group_membership" "api" {
  name  = "sentinel-api-members"
  group = aws_iam_group.api.name
  users = [aws_iam_user.api.name]
}
resource "aws_iam_group_policy" "api" {
  name  = "send-only"
  group = aws_iam_group.api.name
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["sqs:SendMessage"], Resource = "arn:aws:sqs:us-east-1:000000000000:${aws_sqs_queue.events.name}" }]
  })
}
resource "aws_iam_group" "worker" {
  name = "sentinel-worker-runtime"
}
resource "aws_iam_group_membership" "worker" {
  name  = "sentinel-worker-members"
  group = aws_iam_group.worker.name
  users = [aws_iam_user.worker.name]
}
resource "aws_iam_group_policy" "worker" {
  name  = "evidence-only"
  group = aws_iam_group.worker.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility"], Resource = "arn:aws:sqs:us-east-1:000000000000:${aws_sqs_queue.events.name}" },
      { Effect = "Allow", Action = ["s3:PutObject", "s3:GetObject"], Resource = "arn:aws:s3:::${aws_s3_bucket.evidence.bucket}/evidence/v1/*" },
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], Resource = "arn:aws:dynamodb:us-east-1:000000000000:table/${aws_dynamodb_table.index.name}" },
      {
        Effect   = "Allow"
        Action   = ["kms:GenerateDataKey", "kms:Decrypt"]
        Resource = aws_kms_key.evidence.arn
        Condition = {
          StringEquals = { "kms:ViaService" = "s3.us-east-1.amazonaws.com" }
          StringLike   = { "kms:EncryptionContext:aws:s3:arn" = "arn:aws:s3:::sentinel-evidence/evidence/v1/*" }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["kms:GenerateDataKey", "kms:Decrypt"]
        Resource = aws_kms_key.index.arn
        Condition = {
          StringEquals = {
            "kms:ViaService"                                  = "dynamodb.us-east-1.amazonaws.com"
            "kms:EncryptionContext:aws:dynamodb:tableName"    = "sentinel-index"
            "kms:EncryptionContext:aws:dynamodb:subscriberId" = "000000000000"
          }
        }
      }
    ]
  })
}

output "queue_url" {
  value = aws_sqs_queue.events.url
}
