variable "name" { type = string }
variable "instance_type" { type = string }
variable "pools" { type = list(string) }
variable "root_volume_gb" { type = number }
variable "vpc_id" { type = string }
variable "subnet_id" { type = string }
variable "ami_id" { type = string }
variable "api_url" { type = string }
variable "worker_token_ssm_parameter" { type = string }
variable "asset_bucket_arn" { type = string }
variable "worker_image" { type = string }

data "aws_region" "current" {}
data "aws_caller_identity" "current" {}

# No inbound rules at all: workers only pull from the API.
resource "aws_security_group" "worker" {
  name_prefix = "${var.name}-"
  vpc_id      = var.vpc_id
  description = "IMS GPU worker - egress only"

  egress {
    description = "HTTPS to API, object storage, registry"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_iam_role" "worker" {
  name_prefix = "${var.name}-"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy" "worker" {
  role = aws_iam_role.worker.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = "${var.asset_bucket_arn}/*" },
      { Effect = "Allow", Action = ["ssm:GetParameter"],
        Resource = "arn:aws:ssm:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:parameter${var.worker_token_ssm_parameter}" },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "ssm_core" {
  role       = aws_iam_role.worker.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore" # shell access via SSM, no SSH
}

resource "aws_iam_instance_profile" "worker" {
  name_prefix = "${var.name}-"
  role        = aws_iam_role.worker.name
}

resource "aws_instance" "worker" {
  ami                         = var.ami_id
  instance_type               = var.instance_type
  subnet_id                   = var.subnet_id
  vpc_security_group_ids      = [aws_security_group.worker.id]
  iam_instance_profile        = aws_iam_instance_profile.worker.name
  associate_public_ip_address = false

  metadata_options {
    http_tokens = "required" # IMDSv2 only
  }

  root_block_device {
    volume_size = var.root_volume_gb
    volume_type = "gp3"
    encrypted   = true
  }

  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    api_url         = var.api_url
    token_parameter = var.worker_token_ssm_parameter
    region          = data.aws_region.current.name
    pools           = join(",", var.pools)
    worker_image    = var.worker_image
  })

  tags = { Name = var.name, Pools = join(",", var.pools) }
}

output "instance_id" { value = aws_instance.worker.id }
output "private_ip" { value = aws_instance.worker.private_ip }
