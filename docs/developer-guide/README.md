# Developer guide

## Local setup

```powershell
# Windows (PowerShell)          # Linux/macOS: scripts/dev-setup.sh
.\scripts\dev-setup.ps1         # venv, backend deps, migrations, seed, npm install
```

Manual steps:

```bash
python -m venv .venv-backend && .venv-backend/Scripts/pip install -r services/api/requirements.txt -r services/api/requirements-dev.txt
cd services/api
export IMS_DATABASE_URL=sqlite:///./dev.db     # or postgresql+psycopg://ims:ims@localhost:5432/ims
export IMS_BOOTSTRAP_ADMIN_EMAIL=admin@example.com IMS_BOOTSTRAP_ADMIN_PASSWORD='ChangeMe123!'
alembic upgrade head
uvicorn app.main:app --reload                  # http://localhost:8000/api/v1/docs
# web
npm install && npm run dev -w apps/web         # http://localhost:3000
```

Redis is optional in development: rate limiting falls back to an in-process counter, and backups run in a
thread. Without a GPU worker, generation jobs stay **queued** with an explanatory message. Run a worker on a
machine with an NVIDIA GPU (see `workers/inference/README.md`), or set `IMS_ALLOW_CPU=1` for slow
real-diffusion runs on CPU with the small dev model.

## Code layout (API)

```
services/api/app/
  core/       config, db, security (hashing, JWT, Fernet), deps (auth + tenancy), storage, rate limits, TOTP
  models.py   SQLAlchemy models (50 tables)
  schemas.py  request schemas          serializers.py  response shaping + signed URLs
  services/   jobs (queue/scheduler/credits), moderation, prompts, presets, identity, uploads, captions, seed…
  api/        routers: auth, orgs (orgs/brands/devices/api-keys), dashboard (+ws), models (creation+identity),
              studio (photoshoots/products/garments), assets (images/editor/projects/files), content
              (influencers/campaigns/calendar), billing, workers (internal protocol), admin
  tasks.py    Celery tasks            cli.py  seed / create-admin / grant-credits
```

### Adding a feature
1. Add or modify models → `alembic revision --autogenerate -m "..."` → review the migration → `alembic check`.
2. Add schemas and a router endpoint. Use `require("perm")` for authorization and `get_owned()` for tenant-scoped
   lookups, and set `owner_id=user.id, org_id=user.org_id` on new rows.
3. For GPU work, call `jobs.enqueue(...)` (it handles moderation, quota, credits and scheduling), add the job
   type to `JobType`/`POOL_BY_TYPE`, and implement the handler in `workers/inference` (protocol doc).
4. Write tests in `services/api/tests` using the `register`, `admin` and `FakeWorker` fixtures, then regenerate
   `docs/api/openapi.json` and `packages/shared-types`.

## Tests

```bash
scripts/run-tests.sh            # everything
cd services/api && pytest -q    # API: auth, security sweep, tenancy, scheduling, workflows (55 tests)
cd workers/inference && pytest  # worker protocol & handlers
cd ai-engine && pytest          # registry licence gating, quality metrics, labelling, runtime
npm test -w apps/web            # web unit tests;  npx tsc --noEmit; npm run lint
```

`FakeWorker` (tests only) speaks the real worker protocol with synthetic bytes, so it verifies orchestration, not
AI output quality. AI quality is evaluated with `tests/ai-quality` on GPU hardware.

## Conventions
* Every endpoint lives under `/api/v1`. Never break a response shape in place; add fields or a new version.
* No secrets in code: everything comes from `IMS_*` environment variables (`.env.example`).
* Never fake a generation result. If a capability is unavailable, raise `EngineUnavailable` in the worker or
  return 409/503 from the API with a clear reason.
* Weights may only be loaded from the registry, and only safetensors with an approved licence.
