variable "region" {
  type    = string
  default = "us-east-1"
}

variable "environment" {
  type    = string
  default = "production"
}

variable "asset_bucket_name" {
  type        = string
  description = "Globally unique S3 bucket name for generated assets"
}

variable "vpc_id" {
  type = string
}

variable "private_subnet_id" {
  type        = string
  description = "Private subnet with NAT egress (workers get no public IP)"
}

variable "gpu_ami_id" {
  type        = string
  description = "GPU-ready AMI (e.g. AWS Deep Learning Base GPU AMI, Ubuntu 22.04) - pin and review"
}

variable "api_url" {
  type        = string
  description = "HTTPS URL of the API that workers pull jobs from"
}

variable "worker_token_ssm_parameter" {
  type        = string
  description = "Name of the SSM SecureString parameter holding IMS_WORKER_TOKEN"
}

variable "worker_image" {
  type    = string
  default = "registry.example.com/ims/worker:1.0.0"
}

variable "gpu_workers" {
  description = "Worker groups keyed by name. Instance types are planning defaults - validate with benchmarks."
  type = map(object({
    instance_type  = string
    pools          = list(string)
    root_volume_gb = number
  }))
  default = {
    image = { instance_type = "g6e.xlarge", pools = ["image", "edit", "cpu"], root_volume_gb = 500 } # L40S 48GB class
  }
}
