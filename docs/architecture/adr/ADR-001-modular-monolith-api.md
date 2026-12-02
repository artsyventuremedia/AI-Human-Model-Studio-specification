# ADR-001: One modular API service instead of 17 micro-services

**Status:** accepted

**Context.** The specification lists many backend "services" (auth, user, organization, project, model profile,
identity, generation, photoshoot, garment, image edit, influencer, campaign, asset, billing, notification,
device, GPU scheduling, admin) and also says *"Do not create duplicate services unnecessarily."*
All of these services share one PostgreSQL schema, one tenancy model and one permission model. Most requests
touch three or more of them in one transaction: for example, a photoshoot request reads identity, writes a job,
records usage and debits credits.

**Decision.** Implement each service as a **module** of one FastAPI application (`services/api/app/api/*`,
`services/api/app/services/*`). Each module has its own router, schemas and service functions. Everything runs as
one horizontally scalable deployment. The workloads that genuinely scale differently are deployed separately:

| Deployable | Why separate |
|---|---|
| `api` (N replicas behind NGINX) | stateless HTTP |
| `celery-worker` / `celery-beat` | CPU background work |
| `gpu-worker-*` per pool | GPU-bound, scale on queue depth |
| `web` | static/SSR frontend |
| `local-agent` | runs on customer hardware |

**Consequences.** Cross-module operations stay ACID. There's no inter-service RPC or distributed-transaction
complexity, and one OpenAPI document covers everything. A module can be extracted later if its scaling profile
diverges, because modules only communicate through service functions and the database.
