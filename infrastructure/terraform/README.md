# Terraform (skeleton)

> **Review before `terraform apply`.** This is a minimal starting point, not a hardened production landing zone.
> It provisions billable GPU instances. Have your cloud and security teams review instance types, quotas, IAM,
> networking, encryption and cost before applying.

It creates, on AWS:

- One private-subnet GPU VM per entry in `gpu_workers`. Instances have no public IP and a security group with
  **no inbound rules**; egress is limited to HTTPS. Workers pull jobs from the API.
- An S3 bucket for assets with SSE, versioning, public access blocked and TLS-only access.
- An IAM role for workers that can read and write only that bucket.

```bash
cd infrastructure/terraform
cp terraform.tfvars.example terraform.tfvars   # edit
terraform init && terraform plan
```

Other clouds: the `modules/gpu-worker` interface (`instance_type`, `subnet_id`, `pools`, `api_url`,
`worker_token_ssm_parameter`) is deliberately small, so it can be re-implemented for GCP or Azure with the same
variables.

The worker token is read at boot from SSM Parameter Store (SecureString). It is never placed in Terraform state as
plain text. Create the parameter out-of-band first.
