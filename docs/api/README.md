# API documentation

* **Interactive docs:** `GET /api/v1/docs` (Swagger UI) and `/api/v1/redoc` on a running API.
* **Machine-readable spec:** [`openapi.json`](openapi.json). Regenerate it with
  `cd services/api && python -c "import json; from app.main import app; json.dump(app.openapi(), open('../../docs/api/openapi.json','w'), indent=1)"`.
* **Worker protocol:** [`worker-protocol.md`](worker-protocol.md).

## Conventions
* **Versioning:** every route is under `/api/v1`.
* **Authentication:** `Authorization: Bearer <access JWT | ims_ API key>`.
* **Request headers:**

  | Header | Purpose |
  |---|---|
  | `X-Org-Id` | Active organization; defaults to the personal org |
  | `X-Execution-Mode` | `auto`, `local`, `cloud` or `private` |
  | `X-Target-Device` | Device ID for local execution |
  | `X-Quality-Mode` | `fast`, `balanced` or `max_identity` |

* **Errors:** `{"detail": ...}` with standard status codes:

  | Code | Meaning |
  |---|---|
  | 401 | Unauthenticated |
  | 402 | Insufficient credits |
  | 403 | Permission denied, or viewer role |
  | 404 | Not found or outside your tenant |
  | 409 | State conflict |
  | 422 | Validation failure, or `{"error":"content_policy","reasons":[...]}` |
  | 429 | Rate limit or quota exceeded |

* **Long operations:** these return **202** with a job object. Track the job through the WebSocket
  `/api/v1/ws?token=…&org_id=…`, or by polling `GET /api/v1/generation/jobs/{id}`, which includes its images
  once complete.
* **Files:** responses contain expiring signed URLs (`/api/v1/assets/files/{key}?exp=…&sig=…`).

## Endpoint families

| Prefix | Purpose |
|---|---|
| `/auth` | register, login (MFA), refresh (rotation), logout, me, settings, password, sessions, MFA |
| `/organizations`, `/brands`, `/devices`, `/api-keys` | tenancy, members/teams, policies, GPU visibility, brands, desktop devices, API keys |
| `/dashboard`, `/notifications`, `/reports`, `/ws` | dashboard data, notifications, misuse reports, realtime |
| `/presets`, `/categories` | photography presets, built-in and custom model categories |
| `/generation` | candidate generation, refine, regenerate, jobs (list, get, cancel) |
| `/models` | model library, versions, duplicate, archive, references, reference sets, identity generation, LoRA training |
| `/identity/consents` | real-person consent records |
| `/photoshoots` | multi-pose photoshoot batches |
| `/products`, `/garments` | product uploads, cutouts, batch try-on, outfit replacement, colour variations, outfits |
| `/editor/edits` | inpaint, outpaint, background, object removal, face refine, restore, upscale, relight, variations |
| `/assets` | image library, favourites, tags, ZIP export, uploads, signed files, search |
| `/projects` | projects, folders, assets, duplicate, archive, revisions |
| `/influencers`, `/campaigns`, `/calendar` | influencer and ambassador personas, captions, ideas, content generation, campaigns, calendar |
| `/billing` | plans, summary, usage, transactions, subscribe, credits |
| `/workers` | internal worker protocol |
| `/admin` | administration (users, roles, orgs, quotas, billing, jobs, queue, workers, storage, config, AI registry, logs, moderation, reports, consents, security alerts, backups) |
