# Kubernetes deployment

Kustomize base and overlays:

```bash
kubectl apply -k infrastructure/kubernetes/overlays/staging
kubectl apply -k infrastructure/kubernetes/overlays/production
```

## Prerequisites

- **ingress-nginx** with snippet annotations allowed (see the note in `base/ingress.yaml`), plus **cert-manager**
  with a `letsencrypt` ClusterIssuer.
- **NVIDIA GPU Operator** (or device plugin + drivers) on the GPU nodes. Label the nodes
  `ims.ai/gpu-pool=image|training` and taint them `nvidia.com/gpu=present:NoSchedule`.
- A **ReadOnlyMany** volume for model weights (`ims-models` PVC), pre-populated by the licence-checked install
  script (`infrastructure/gpu-workers/install_models.sh`). Workers mount it read-only.
- The `ims-secrets` Secret, created out-of-band from `base/secret.template.yaml` (use External Secrets, Sealed
  Secrets or SOPS in production).
- The `monitoring` namespace running Prometheus (kube-prometheus-stack). The worker metrics and network policies
  assume it.

## Stateful services: use managed offerings

PostgreSQL and Redis are **not** deployed by these manifests. Use managed services (RDS/Cloud SQL/Azure Database
for PostgreSQL 16, ElastiCache/Memorystore for Redis 7) with automated backups, encryption at rest and private
networking. If you must self-host, use a mature operator (CloudNativePG, Redis Operator) rather than plain
StatefulSets. Object storage should be S3, GCS (S3 interop) or a self-hosted S3 store (SeaweedFS, Ceph), with server-side encryption.

Replace the placeholder CIDRs (`10.0.0.0/8`) in `base/networkpolicies.yaml` with the real private ranges of your
managed data services.

## Scaling

- The API, web and Celery tiers scale with CPU-based HPAs.
- GPU workers pull jobs from the API, so adding replicas adds capacity without any routing changes. For
  queue-driven autoscaling, use KEDA with a Prometheus trigger on `ims_queue_depth{pool="image"}`.
- Training runs in a separate Deployment and node pool, so it never blocks image generation.
- Workers drain on SIGTERM: they finish the in-flight job within `terminationGracePeriodSeconds`.
