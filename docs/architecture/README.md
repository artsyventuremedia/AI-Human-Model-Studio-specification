# Architecture

```
                         ┌──────────────── public internet ────────────────┐
  Browser (Next.js) ───► │ NGINX (TLS, rate limits, security headers)      │ ◄─── Desktop app (Tauri 2)
                         └───────┬─────────────────────────┬───────────────┘        │ device auth
                                 │ /                       │ /api/v1                  │
                         ┌───────▼──────┐        ┌─────────▼──────────┐   pull jobs  │
                         │ web (Next.js)│        │ api (FastAPI)      │◄─────────────┘ local agent
                         └──────────────┘        │  auth/orgs/RBAC    │                (user's GPU)
                                                 │  domain services   │
                                                 │  job scheduler     │◄──── pull jobs (HTTPS, worker token)
                                                 └──┬───────┬──────┬──┘        ┌──────────────────────┐
                                    ┌───────────────┘       │      └──────────►│ GPU worker pools     │
                              ┌─────▼─────┐   ┌─────────────▼┐   ┌───────────┐ │ image | edit | train │
                              │PostgreSQL │   │ Redis        │   │ S3 store  │ │ training | cpu       │
                              │(jobs,     │   │ rate limits, │   │ assets    │ │ (cloud or private,   │
                              │ tenancy)  │   │ Celery broker│   │ backups   │ │  no inbound ports)   │
                              └───────────┘   └──────┬───────┘   └───────────┘ └──────────────────────┘
                                              ┌──────▼───────┐
                                              │ Celery worker│ thumbnails, retention purge, backups,
                                              │ + beat       │ stale-job failover, credit renewal
                                              └──────────────┘
```

## Repository map

| Path | Contents |
|---|---|
| `services/api` | FastAPI application: all versioned REST endpoints, WebSocket, scheduler, Celery tasks, Alembic migrations, tests |
| `ai-engine` | `ims_ai` inference framework: registry, runtime, generation, identity, pose, segmentation, try-on, editing, face, upscale, training, quality, safety, labelling |
| `workers/inference` | `ims_worker`: pull-based worker process that runs `ims_ai` for one or more pools |
| `apps/web` | Next.js + Tailwind + shadcn-style UI, Zustand, React Query |
| `apps/desktop` | Tauri 2 Windows app embedding the web UI's static export + native commands |
| `apps/local-agent` | `ims_local_agent`: runs `ims_worker` on the user's GPU with device credentials |
| `packages/*` | shared TypeScript types (generated from OpenAPI), API client, UI components |
| `database/` | exported PostgreSQL DDL, pointers to migrations and seeds |
| `infrastructure/` | Dockerfiles, compose, Kubernetes (Kustomize), NGINX, monitoring, GPU host scripts, Terraform skeleton |
| `scripts/` | backup/restore, dev setup, desktop build, test runners |
| `docs/` | this documentation |

## Request → result flow (generation workflow)

1. **Receive** — `POST /api/v1/generation/generate` (or photoshoot, try-on, edit …).
2. **Validate** — Pydantic schemas (adult age range, sizes, enums); prompt composed from structured attributes.
3. **Moderate** — `services/moderation.py` blocks minors, sexual content, impersonation, violence, hate; events logged.
4. **Authorize** — platform RBAC permission (`studio:use`, `training:use`…) + org role (viewers read-only) + tenant scoping.
5. **Quota & credits** — per-user/org daily units (`usage_quotas` → org policy → plan), credit balance check.
6. **Create job** — `generation_jobs` + `generation_parameters` (pool, execution mode, quality mode).
7. **Schedule** — job waits in PostgreSQL; eligible workers (by pool, location, org, device) claim with `SKIP LOCKED`.
8. **Execute** — worker runs `ims_ai`; reports progress; honours cancellation.
9. **Quality & safety** — worker runs NSFW classifier (fail-closed), identity similarity, garment fidelity; adds AI labels.
10. **Store** — results uploaded to API → object storage, thumbnails, links (model refs, edits, variations, products).
11. **Progress** — job row updates; WebSocket `/api/v1/ws` pushes changes, `GET /generation/jobs?active=true` as fallback.
12. **Notify** — `notifications` row on success/failure; failures refund credits; nothing is hidden.

See `docs/architecture/adr/` for the decisions behind each part.
