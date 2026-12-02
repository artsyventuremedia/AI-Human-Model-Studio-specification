terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.60" }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "ai-human-model-studio", Environment = var.environment }
  }
}

# ------------------------------------------------------------ asset storage
resource "aws_s3_bucket" "assets" {
  bucket = var.asset_bucket_name
}

resource "aws_s3_bucket_public_access_block" "assets" {
  bucket                  = aws_s3_bucket.assets.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "assets" {
  bucket = aws_s3_bucket.assets.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "assets" {
  bucket = aws_s3_bucket.assets.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "aws:kms" }
  }
}

resource "aws_s3_bucket_policy" "tls_only" {
  bucket = aws_s3_bucket.assets.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.assets.arn, "${aws_s3_bucket.assets.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

# ------------------------------------------------------------ GPU workers
module "gpu_worker" {
  source   = "./modules/gpu-worker"
  for_each = var.gpu_workers

  name                       = "ims-${var.environment}-${each.key}"
  instance_type              = each.value.instance_type
  pools                      = each.value.pools
  root_volume_gb             = each.value.root_volume_gb
  vpc_id                     = var.vpc_id
  subnet_id                  = var.private_subnet_id
  ami_id                     = var.gpu_ami_id
  api_url                    = var.api_url
  worker_token_ssm_parameter = var.worker_token_ssm_parameter
  asset_bucket_arn           = aws_s3_bucket.assets.arn
  worker_image               = var.worker_image
}
