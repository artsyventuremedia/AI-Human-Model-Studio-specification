# AI Human Model Studio

A self-hosted platform for creating **fictional, adult, photorealistic virtual models**, keeping their identity
consistent across generations, and producing photoshoots, e-commerce try-on imagery, edits, influencer and
brand-ambassador content. It is delivered as a web app and a Windows desktop app, with hybrid
local, cloud and private GPU execution.

There's no third-party image-generation API: inference runs in this repository's own engine (`ai-engine`, built
on PyTorch and Diffusers) on GPUs you control.

| | |
|---|---|
| Status, test results, known gaps | [PROJECT_STATUS.md](PROJECT_STATUS.md) |
| Architecture & decisions | [docs/architecture](docs/architecture/README.md) |
| Install & production deployment | [docs/deployment](docs/deployment/README.md) |
| API | [docs/api](docs/api/README.md) · [worker protocol](docs/api/worker-protocol.md) |
| Database | [docs/database](docs/database/README.md) |
| AI models & licensing | [docs/ai-models](docs/ai-models/README.md) |
| Developer guide | [docs/developer-guide](docs/developer-guide/README.md) |
| User manual | [docs/user-manual](docs/user-manual/README.md) |

## Quick start (development)

```powershell
.\scripts\dev-setup.ps1                     # or scripts/dev-setup.sh
cd services/api; uvicorn app.main:app --reload
npm run dev -w apps/web
```

## Quick start (Docker)

```bash
cp .env.example .env    # set all secrets
docker compose up -d
docker compose --profile gpu up -d          # on hosts with NVIDIA GPUs
```

## Responsible use
The platform generates adults only (21+ appearance), blocks sexual content and impersonation, requires
verified consent for any real-person reference, labels every output as AI-generated, and adds disclosure to
generated captions. See [ADR-002](docs/architecture/adr/ADR-002-tenancy-and-security.md).
