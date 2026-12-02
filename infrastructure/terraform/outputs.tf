output "asset_bucket" {
  value = aws_s3_bucket.assets.bucket
}

output "gpu_worker_instance_ids" {
  value = { for k, m in module.gpu_worker : k => m.instance_id }
}

output "gpu_worker_private_ips" {
  value = { for k, m in module.gpu_worker : k => m.private_ip }
}
