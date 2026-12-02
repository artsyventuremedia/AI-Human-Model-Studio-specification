# PROJECT_STATUS

_Last updated: 2026-12-02 · Milestone 4: Windows installer built and installation verified; video module removed (scope change); real generation verified end to end
on CPU; PostgreSQL, browser and backup/restore verified_

**Scope change (2026-12-02):** the product owner removed video generation. All video endpoints, the job type and
pool, `video_jobs` (dropped by migration `0002`, which also deletes existing video data), the UI, the engine
module, the worker handler, registry entries, infrastructure and docs are removed. Re-verified afterwards:
API 63/63 on SQLite and PostgreSQL (including the data migration), engine 38, worker 26 (+6 real-diffusers),
local agent 7, web vitest 18, browser E2E 17, web builds clean.

## Development environment
* Windows 11, 31.7 GB RAM, **Intel Iris Xe only, so no NVIDIA GPU**, Python 3.12, Node 26, Microsoft Edge.
* **Not installed:** Docker or Rust.
* **PostgreSQL 16:** run embedded through `pgserver`, real binaries including `pg_dump` and `pg_restore`.
* **Network to Hugging Face:** about 20 KB/s to 1 MB/s, which limits which weights can be downloaded here.

## Verification results (all run 2026-12-02)

| What | How | Result |
|---|---|---|
| **Real image generation** (SD 1.5, production engine) | `tests/ai-quality/cpu_verify.py` | ✅ photorealistic output, [`cpu_verification.png`](tests/ai-quality/cpu_verification.png); licence-gated install, checksum recorded, AI labels and IPTC XMP |
| **Full stack with real weights**: real API + real worker process + SD 1.5 | `tests/e2e/full_stack_e2e.py --real` | ✅ category generation → served asset with AI labels → save model → inpaint, outpaint, upscale → dashboard ([results](tests/e2e/results-real.json), [outputs](tests/e2e/output-real/)) |
| Full stack with the tiny test checkpoint | `tests/e2e/full_stack_e2e.py` | ✅ |
| Real diffusers through the engine and handlers (txt2img, img2img, variation, inpaint, outpaint, relight, upscale, remove-object, restore, face-refine guard, capability reporting) | `IMS_RUN_INTEGRATION=1 pytest workers/inference/tests/test_integration_real_engine.py` | ✅ 6 passed |
| API on SQLite | `cd services/api && pytest` | ✅ 63 passed |
| API on **PostgreSQL 16** | `python services/api/tests/run_postgres.py` | ✅ 63 passed, including 8 parallel workers racing for jobs |
| **Backup & restore drill** (PostgreSQL) | `python tests/ops/backup_restore_drill.py` | ✅ encrypted at rest; 52 tables and 78/78 rows restored; encrypted columns decrypt ([results](tests/ops/drill_results.json)) |
| **Browser E2E** (Edge, real API, static export) | `npm run test:e2e -w apps/web` | ✅ 17 passed, stable over repeated runs |
| AI engine unit tests | `pytest ai-engine/tests` | ✅ 38 passed |
| Worker unit tests | `pytest workers/inference/tests` | ✅ 26 passed (+6 integration, opt-in) |
| Local agent | `pytest apps/local-agent/tests` | ✅ 7 passed |
| Web unit tests / API client | `vitest` | ✅ 18 / 9 passed |
| Web type check, lint, builds | `tsc`, `eslint`, `next build` (standalone and export) | ✅ clean |
| Migrations | upgrade → downgrade → upgrade; `alembic check` | ✅ no drift |
| Desktop (Tauri) Rust unit tests | `cargo test` (apps/desktop/src-tauri) | ✅ 6 passed |
| **Windows installers** | `npx tauri build --bundles nsis,msi` | ✅ `AI Human Model Studio_1.0.0_x64-setup.exe` (3.0 MB) and `…_x64_en-US.msi` (4.0 MB) |
| **Windows installation test** | silent NSIS install → launch ×3 → screenshot → silent uninstall | ✅ installs per-user, listed in Apps & features, window renders the studio ([screenshot](docs/user-manual/images/desktop-sign-in.png)), uninstalls cleanly |
| Docker / Kubernetes | syntax only | ❌ **not run** (no Docker) |
| GPU, SDXL, identity, try-on, LoRA on real weights | — | ❌ **not run** (no NVIDIA GPU) |

## Bugs found and fixed this milestone
These were caught by testing against real systems rather than fakes. Each would have broken production.

| # | Bug | Found by | Fix |
|---|---|---|---|
| 1 | **Workers could never claim jobs on PostgreSQL** (`FOR UPDATE` on an outer join) | PostgreSQL suite | lock only the job row (`FOR UPDATE OF generation_jobs SKIP LOCKED`) |
| 2 | Race: concurrent workers could claim the same job (non-PostgreSQL databases) | parallel-claim test | atomic compare-and-set `UPDATE … WHERE status='queued'` |
| 3 | **Every web studio page spun forever** (store hydration flag never set) | browser E2E | hydration flag set after mount |
| 4 | **Every outpaint crashed** (mask paste size mismatch) | real-diffusers integration | fixed mask construction |
| 5 | img2img / inpaint crashed when `steps × strength < 1` | real-diffusers integration | `effective_steps()` guard |
| 6 | Composed prompts exceeded CLIP's 77-token limit; style, scene and quality were silently cut | worker logs | priority-ranked prompt composition within a token budget, plus tests |
| 7 | Outpainting invented extra people at the edges | visual inspection of real output | environment-only fill prompt and negative guidance (verified visually) |
| 8 | Engine advertised `face_refine` without OpenCV; OpenCV 5 removed the Haar detector | integration | Python-dependency checks in capability reporting; `opencv<5` pin |
| 9 | Users weren't told *why* identity jobs waited (worker online but lacking weights) | real-model E2E | capability-aware queue message |
| 10 | Attention slicing made CPU inference about 4× slower | profiling | opt-in on CPU (`IMS_ATTENTION_SLICING=1`) |
| 11 | Per-user API limit (120/min) too low for the SPA; actions failed with 429 | browser E2E | default 600/min; generation stays 20/min; auth limits configurable |
| 12 | Backups from the Celery task had no restore path | backup drill | `python -m app.cli restore-backup KEY TARGET --confirm` |

## Added this milestone
* **ClamAV upload scanning** (clamd `INSTREAM`): fail-closed, covers PDFs, `clamav` service in Compose, tests with
  a protocol-level fake clamd.
* **Single model registry:** the API seeds from `ai-engine/model-registry/models.yaml`, which is copied into the
  API image.
* **Model favourites, identity report and image review status** are exposed in the API, and the web uses them
  instead of tag workarounds.
* Edit `steps` control; browser E2E suite; PostgreSQL test runner; backup/restore drill; full-stack E2E script.

## Acceptance tests (spec §29)

| # | Test | Status |
|---|---|---|
| 1–3 | Male and female models, all 6 categories | ✅ API (12 cases); ✅ **real image generated** (Indian Ethnic, SD 1.5); browser ✅ |
| 4–5 | Customize appearance, save identity | ✅ API + browser; ✅ save model in the real-model E2E |
| 6–9 | Identity reuse, outfit change, multiple poses, batch photoshoots | ✅ orchestration · ❌ real identity quality (needs IP-Adapter + SDXL on GPU) |
| 10–11 | Product upload and visualisation | ✅ orchestration + browser upload · ❌ real try-on (needs segmentation/IP-Adapter weights) |
| 12 | Edit images | ✅ **real** inpaint, outpaint, upscale, relight, variation, remove-object, restore |
| 13–14 | Influencers, brand ambassadors | ✅ API + browser (captions with disclosure) |
| 15 | Videos | ➖ removed from scope by the product owner |
| 16 | Organise & export | ✅ |
| 17–19 | Local, cloud, private GPU; switching | ✅ scheduling logic; real worker process verified (CPU) · ❌ GPU hardware |
| 20 | Concurrent jobs | ✅ including a PostgreSQL parallel race |
| 21, 24 | Permissions, tenant isolation, security | ✅ API + browser + route-wide security sweep |
| 22 | Windows installation | ✅ installer built and install/launch/uninstall verified (unsigned build) |
| 23 | Backup & recovery | ✅ drill on PostgreSQL |

**Not declared complete (§33 rule 20):** two items remain. GPU-dependent AI quality (identity, try-on,
LoRA, SDXL) and a Docker deployment.

## Known gaps
1. **No NVIDIA GPU here:** SDXL, IP-Adapter identity conditioning, try-on and LoRA training haven't
   run with real weights. Identity and garment QC thresholds are uncalibrated.
2. **Desktop release hardening:** the installer is **unsigned** (Windows SmartScreen will warn), and the updater
   public key, update endpoint and CSP API origin (`api.example.com`) are placeholders that must be set to your real
   domains before distribution.
3. **Docker Compose and Kubernetes not run.**
4. **Pose control is prompt-only** until the ControlNet licence is reviewed; no talking-avatar model is bundled.
5. **Manual-invoice payments only.** Licence classifications are engineering assessments, not legal advice.
6. **Browser E2E doesn't cover** flows that need finished GPU jobs, real-time WebSocket push in the browser, or
   the desktop-only page.

## Next tasks
1. **GPU host (≥24 GB VRAM):**
   * `ims-models install sdxl-base ip-adapter-plus-face-sdxl ip-adapter-plus-sdxl rembg real-esrgan …`.
   * Run `tests/e2e/full_stack_e2e.py --real` there, then extend it to identity, try-on and photoshoot.
   * Calibrate the QC thresholds and benchmark VRAM and latency.
2. Code-sign the installer, set the real API/updater domains and the updater signing key, then test the local
   agent with a real GPU.
3. `docker compose up` on Linux (including ClamAV) and repeat the drill against the containerised stack.
4. Extend browser E2E to completed-job flows once a GPU worker is available in CI.
