# ims-agent: local GPU agent

The agent runs the self-hosted inference engine on a creator's own workstation GPU. It uses the same job contract as
the cloud workers ([worker protocol](../../docs/api/worker-protocol.md)). It only makes outbound HTTPS calls, so
nothing on the workstation is exposed to the network.

## Install

```powershell
py -3.11 -m venv .venv; .\.venv\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cu124   # match your NVIDIA driver
pip install -r ..\..\workers\inference\requirements.txt
pip install ..\..\ai-engine ..\..\workers\inference .
```

## Pair the device

1. Register the device from the desktop app (or call `POST /api/v1/devices`). The response returns
   `device_id` and `device_secret`, and the secret is shown only once.
2. Pair the agent with those values:

Credentials are read from environment variables only, never from CLI arguments, so they don't show up in process
listings. The desktop app sets them when it starts the agent. To persist them for manual runs:

```powershell
$env:IMS_DEVICE_ID="<id>"; $env:IMS_DEVICE_SECRET="<secret>"
ims-agent pair --api-url https://studio.example.com
```

On Windows, the secret is encrypted with DPAPI and bound to your Windows account in
`%APPDATA%\AIHumanModelStudio\agent.json`. On other platforms, the file is stored with mode 0600.

## Commands

`detect`, `list`, `install` and `remove` write JSON only to stdout. Logs go to stderr.

| Command | Purpose |
|---|---|
| `ims-agent detect` | JSON report of CUDA/ROCm/MPS devices, VRAM, utilisation and temperature |
| `ims-agent list` | Model registry with licence status, deployability and local install state |
| `ims-agent install sdxl-base ip-adapter-plus-face-sdxl` | Licence-gated, checksum-recorded install; prohibited or unreviewed models are refused |
| `ims-agent remove <name>` | Delete local weights |
| `ims-agent run --pools image,edit,cpu` | Start the worker (`location=local`) and the status endpoint |

The agent only claims jobs that belong to its device's organization and that use execution mode `auto` or `local`.
If a job targets a specific device, only that device can claim it.

Without a usable GPU (or required weights), the agent reports `status=unavailable` with the reason and claims
nothing. To allow slow CPU inference, set `IMS_ALLOW_CPU=1`.

## Status endpoint (for the Tauri app)

The port comes from `IMS_AGENT_STATUS_PORT` (default `8765`).

| Request | Effect |
|---|---|
| `GET /status` | Returns `{worker_id, status, status_detail, running: true, current_job, gpus, ...}` |
| `GET /models` | Returns the registry summary |
| `POST /shutdown` | Stops claiming jobs and hands the running job back to the queue (`fail(retryable=true)`), then the process exits |

- The endpoint is bound to loopback only.
- It rejects requests whose Host header isn't localhost (DNS-rebinding protection).
- CORS is allowed only for Tauri origins.
- Its only state-changing call is `POST /shutdown`, which is subject to the same checks.

## Environment

`IMS_MODELS_DIR` (weights location), `IMS_ALLOW_CPU`, `IMS_VRAM_BUDGET_GB`, `IMS_ACK_RESTRICTED`
(a comma-separated list of model names whose restricted licences you accept), and `IMS_SAFETY_REQUIRED`
(default 1, fail-closed).
