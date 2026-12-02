# ADR-003: PostgreSQL-backed, pull-based GPU job scheduling (Celery only for CPU tasks)

**Status:** accepted

**Context.** GPU work must run on cloud GPUs, on customers' private GPUs and on users' own workstations through
the desktop local agent. GPU workers must never be exposed to the internet. Training jobs must not
block image generation. The system needs retries, cancellation, priorities and failover.

The specification also names Celery. With Celery, every GPU worker needs direct access to the broker (Redis).
That's unacceptable for desktops on the public internet and awkward for customer-hosted GPUs.

**Decision.**
* **Source of truth:** the `generation_jobs` table. Jobs carry a `pool` (image, edit, training or cpu),
  an `execution_mode` (auto, local, cloud or private), an optional `target_device_id`, a `priority` and a
  `quality_mode`.
* **Workers pull work over HTTPS** (`docs/api/worker-protocol.md`): `register → heartbeat → claim → progress →
  results → complete|fail`. Claims use `SELECT … FOR UPDATE SKIP LOCKED`, so many workers can poll safely.
* **Eligibility:**
  * A cloud worker takes `auto` and `cloud` jobs.
  * A private worker takes `auto` and `private` jobs for its own organization only.
  * A local device takes `auto` and `local` jobs for its own organization, optionally only jobs targeted at it.
* **Failover:** a running job whose heartbeat is more than 10 minutes old is re-queued, up to 3 attempts, then
  failed and refunded. Retryable worker errors such as OOM go straight back to the queue.
* **Cancellation:** sets `cancel_requested`. Workers see it on their next progress or heartbeat call.
* **Pool separation:** each worker process declares its pools, so training runs on dedicated workers and
  never starves the image queue.
* **Celery** handles only CPU-side periodic and background tasks: stale-job sweeps, retention purges, encrypted
  backups, session expiry and credit renewal.
* **Unavailable state:** a worker without a usable GPU or with missing or unlicensed weights registers as
  `unavailable` with a reason and claims nothing. Jobs stay queued with an explanatory message. The system never
  fabricates outputs.

**Consequences.** Workers need no inbound connectivity or broker credentials, and the same protocol serves cloud,
private and local GPUs. Polling adds roughly one second of latency; Redis pub/sub (`ims:jobs:<pool>`) can wake
idle workers early when Redis is reachable.
