# PROJECT_STATUS

_Last updated: 2026-12-02 · Milestone 6: Stripe payments; licensed pose control verified on real weights; legal
draft for model licences. Milestone 5: Docker deployment; identity and try-on on real weights._

**Scope change (2026-12-02):** the product owner removed video generation (migration `0002` drops `video_jobs` and
deletes video data).

## Development environment
* Windows 11, 31.7 GB RAM, **Intel Iris Xe only, so no NVIDIA GPU**, Python 3.12, Node 26, Microsoft Edge.
* **Installed for this project:**
  * Rust 1.100 + Visual Studio 2022 C++ Build Tools (desktop app)
  * Docker Engine 29.1 + Compose 2.40 inside WSL2 Ubuntu 26.04 (deployment)
  * embedded PostgreSQL 16 via `pgserver` (tests)
* **AI weights installed** (licence-gated installer, checksums pinned in the registry):
  * SD 1.5 base and SD 1.5 inpainting
  * IP-Adapter Plus Face / Plus (SD 1.5)
  * rembg U²-Net and U²-Net cloth parsing

## Verification results (all run 2026-12-02)

| What | How | Result |
|---|---|---|
| **Real image generation** (SD 1.5, production engine) | `tests/ai-quality/cpu_verify.py` | ✅ photorealistic output ([image](tests/ai-quality/cpu_verification.png)) with AI labels and IPTC XMP |
| **Identity consistency, real weights** | `tests/ai-quality/identity_tryon_verify.py` | ✅ the same person across office, hotel and street; scored 0.759 vs 0.639 for the baseline ([contact sheet](tests/ai-quality/identity_tryon/contact_sheet.png)) |
| **Virtual try-on, real weights** | `tests/ai-quality/tryon_verify.py` | ✅ denim jacket fitted; ΔE 6.0, texture 0.906, face pixels changed 0.0, identity preserved ([result](tests/ai-quality/identity_tryon/tryon_v2_sheet.png)) |
| **Full stack with real weights** (API + worker + SD 1.5) | `tests/e2e/full_stack_e2e.py --real` | ✅ generate → served with AI labels → save model → inpaint, outpaint, upscale → dashboard |
| **Docker Compose deployment** | `docker compose up -d --build` in WSL2 + `tests/deploy/compose_smoke.py` | ✅ all 9 services healthy; **16/16** smoke checks through nginx over HTTPS (ClamAV, S3 storage, Celery backup, HSTS) |
| **`scripts/backup.sh` on the live stack** | compose mode | ✅ AES-256 database dump + rclone mirror of 6 bucket objects |
| Backup & restore drill (PostgreSQL) | `tests/ops/backup_restore_drill.py` | ✅ 52 tables / 78 rows restored; encrypted columns decrypt |
| Real diffusers through engine + handlers | `IMS_RUN_INTEGRATION=1 pytest …/test_integration_real_engine.py` | ✅ 6 passed |
| API (SQLite / **PostgreSQL 16**) | `pytest` / `tests/run_postgres.py` | ✅ 63 / 63, including a parallel-claim race |
| Browser E2E (Edge) | `npm run test:e2e -w apps/web` | ✅ 17 passed |
| AI engine / worker / local agent | pytest | ✅ 43 / 26 (+6 opt-in) / 7 |
| Web unit / API client / type check / lint / builds | vitest, tsc, eslint, next build | ✅ 18 / 9 / clean / clean / both modes |
| Migrations | upgrade → downgrade → upgrade; `alembic check` | ✅ no drift |
| Windows installers + install test | `tauri build`; silent install → launch → uninstall | ✅ NSIS + MSI; app renders; clean uninstall (unsigned) |
| **Pose control, real weights** | `tests/ai-quality/pose_verify.py` | ✅ code-drawn skeletons + ControlNet v1.1 OpenPose; arms-crossed exact, hands-on-hips and walking partial; identity kept ([sheet](tests/ai-quality/identity_tryon/pose_sheet.png)) |
| **Stripe payments** | `services/api/tests/test_stripe.py` (mock Stripe API) | ✅ Checkout, signed webhooks (bad signature and replay rejected), exactly-once settlement, renewal credits, failed-payment notice, cancellation, Customer Portal. **Not yet run against live Stripe** (needs your keys) |
| **SDXL, LoRA training** | `tests/gpu/run_gpu_acceptance.sh` | ❌ **not run: needs an NVIDIA GPU** (LoRA training is CUDA-only by design) |
| Kubernetes | syntax only | ❌ not run (no cluster) |

## Bugs found and fixed in Milestone 5
| # | Bug | Found by | Fix |
|---|---|---|---|
| 1 | **Background tasks never ran in production.** Celery sent to queue `ims-cpu`, but workers listen on `default,media,maintenance` | Docker smoke test | aligned the queue name (backups, retention, failover now run) |
| 2 | **Seeding crashed in the container** (registry path assumed the repo folder depth) | Docker deploy | depth-independent lookup |
| 3 | **Web image could not build** (not workspace-aware; wrong API URL variable; no `public/`) | Docker build | workspace Dockerfile; `NEXT_PUBLIC_API_URL=same-origin` behind nginx |
| 4 | **MinIO images no longer published**, so the stack and backup scripts could not deploy | Docker deploy | SeaweedFS S3 (Apache-2.0) + rclone |
| 5 | Celery containers reported unhealthy (inherited the API's HTTP health check) | Docker deploy | dedicated worker/beat health checks |
| 6 | `.env` from the Windows checkout had CRLF line endings, which broke `backup.sh` | backup run | generator strips CR |
| 7 | **Try-on painted over the model's face** (proportion mask on a reclining pose) | real try-on | U²-Net cloth parsing + mandatory face exclusion |
| 8 | Try-on produced blur (inpainting derived from a non-inpainting model) | real try-on | architecture-matched inpainting model |
| 9 | **Garment QC flagged every valid try-on** (pixel-aligned SSIM on re-posed garments) | real try-on | alignment-free texture gate (SSIM informational) |
| 10 | Identity jobs impossible without SDXL; adapters not paired to the base architecture | identity test | SDXL ↔ SD 1.5 adapter/inpaint pairing |
| 11 | Adapter state tracked per pipeline although pipelines share one UNet, so a stale adapter followed try-on | code review | state tracked on the shared UNet |
| 12 | **Installer marked models "installed" with no weights** (empty-input checksum) | install logs | refuses without weight files; rembg weights hashed; checksums pinned |
| 13 | fp16-only repositories could not load on CPU | install | declared variant always requested (upcast on CPU) |
| 14 | SD 1.5 inpainting failed to load (bundled safety checker) | real try-on | engine's own safety layer used instead |

Earlier milestones fixed 12 further bugs, including PostgreSQL job claiming, a parallel double-claim race, the web
hydration spinner, the outpaint crash and CLIP prompt truncation (see git history).

## Acceptance tests (spec §29)

| # | Test | Status |
|---|---|---|
| 1–3 | Male/female models, all 6 categories | ✅ API + browser + real image |
| 4–5 | Customize appearance, save identity | ✅ |
| **6** | **Same identity in different environments** | ✅ **real weights**: same person across 3 scenes; measurable gain vs baseline |
| **7** | **Change clothing, keep identity** | ✅ **real weights**: try-on with face untouched and identity preserved |
| 8–9 | Multiple poses / batch photoshoots | ✅ licensed pose ControlNet (Apache-2.0 SDXL / OpenRAIL-M SD 1.5) with code-drawn skeletons, verified on real weights |
| **10–11** | **Upload products / product visualisation** | ✅ browser upload + **real try-on** with garment QC |
| 12 | Edit images | ✅ real inpaint, outpaint, upscale, relight, variation, remove-object, restore |
| 13–14 | Influencers, brand ambassadors | ✅ |
| 15 | Videos | ➖ removed from scope |
| 16 | Organise & export | ✅ |
| 17–19 | Local / cloud / private GPU; switching | ✅ scheduling verified; ❌ no NVIDIA hardware |
| 20 | Concurrent jobs | ✅ (PostgreSQL race test) |
| 21, 24 | Permissions, tenancy, security | ✅ |
| 22 | Windows installation | ✅ (unsigned build) |
| **23** | **Backup & recovery** | ✅ drill + live Docker backup (Celery task and `backup.sh`) |

**Not declared complete (§33 rule 20).** What remains needs hardware or business decisions this machine can't
provide:
- **GPU (SDXL quality and LoRA training):** run `tests/gpu/run_gpu_acceptance.sh` on an NVIDIA host. It installs
  the SDXL weights and runs identity, try-on, LoRA and full-stack checks with reports.
- **Release hardening:** code signing, real domains, a payment provider and a licence review.

## Known gaps
1. **SDXL quality and LoRA training haven't run** (no NVIDIA GPU). CPU runs use SD 1.5 with the same mechanisms.
2. **QC thresholds are provisional:** identity 0.72, ΔE 12 and texture 0.85, from small samples. The Haar face
   detector misses small or cropped faces, so a stronger commercially licensed detector is recommended.
3. **Desktop installer is unsigned.** The API and updater domains are placeholders.
4. **Pose adherence varies by pose:** frontal walking is weak. Poses from user photos need a commercially licensed
   estimator such as MediaPipe; the CMU-derived detectors are prohibited.
5. **Stripe** is implemented and mock-tested; it goes live once you create the Prices and webhook and set your keys
   (`docs/deployment/README.md` §9). Licences need a legal review: see the draft at
   `docs/legal/DRAFT-acceptable-use-ai-models.md`. The SDXL/SD licences **require** their use restrictions in your
   Terms of Service.
6. **Kubernetes manifests** are untested on a cluster.

## Next tasks
1. NVIDIA host: `HF_TOKEN=… bash tests/gpu/run_gpu_acceptance.sh`, then calibrate the QC thresholds on real
   catalogue data.
2. Code-sign the installer; set the production domain, TLS certificate and updater key.
3. Legal review of the registry licences; payment provider; Kubernetes staging deployment.

## Technical decisions
See `docs/architecture/adr/`:
* **ADR-001:** modular monolith API.
* **ADR-002:** tenancy and security.
* **ADR-003:** pull-based GPU scheduling.
* **ADR-004:** identity and try-on, including architecture pairing, face protection and texture QC.
