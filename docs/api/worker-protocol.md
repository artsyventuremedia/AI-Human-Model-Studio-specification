# Worker ⇄ API Job Protocol (v1)

All inference workers — cloud GPU workers, private (customer-hosted) GPU workers, and the desktop **local agent** —
use the same pull-based HTTPS protocol. Workers never accept inbound connections, so no GPU worker is ever
exposed to the internet. Base path: `/api/v1/workers`.

## Authentication

| Worker location | Header |
|---|---|
| `cloud`, `private` | `X-Worker-Token: <IMS_WORKER_TOKEN>` (shared secret, rotate via env) |
| `local` (desktop agent) | `Authorization: Device <device_id>:<device_secret>` (issued by `POST /api/v1/devices`) |

Local workers are bound to the device's organization and can only claim that organization's jobs.
`private` workers must send `org_id` at registration and only claim that org's jobs.

## Endpoints

| Method & path | Body | Response |
|---|---|---|
| `POST /register` | `{worker_id, hostname, location, org_id?, pools[], capabilities[], engine, gpus[], loaded_models[], status, status_detail}` | `{worker, registry: [active model registry entries]}` |
| `POST /heartbeat` | `{worker_id, gpus[], current_job_id?, status, status_detail, loaded_models[]}` | `{cancel_job_ids: [], config: {...}}` |
| `POST /claim` | `{worker_id, capabilities[]}` | `204` if nothing to do, else **Job payload** |
| `GET /files/{storage_key}` | – | raw bytes of an input asset |
| `POST /jobs/{id}/progress` | `{progress: 0..1, message}` | `{cancel: bool}` — stop work if `true` |
| `POST /jobs/{id}/results` | multipart: `file`, `meta` (JSON string) | `{asset_id?, storage_key}` |
| `POST /jobs/{id}/complete` | `{result: {}, gpu_seconds}` | job |
| `POST /jobs/{id}/fail` | `{error, traceback?, retryable, blocked}` | job |
| `POST /errors` | `{message, traceback?, context}` | `{ok}` |

`status` values: `online`, `draining`, `unavailable` (engine cannot run: no GPU / missing weights / unlicensed model —
`status_detail` explains why; the API shows this to admins and users and **no jobs are claimed**).

`pools`: `image`, `edit`, `training`, `cpu`. Separate worker processes per pool keep training from
blocking image generation.

### Job payload

```json
{
  "id": "uuid", "job_type": "identity", "pool": "image", "quality_mode": "balanced",
  "params": {
    "prompt": "...", "negative_prompt": "...", "width": 896, "height": 1152, "steps": 30,
    "guidance_scale": 6.0, "seed": 123, "num_images": 4, "strength": null,
    "attributes": {...},
    "inputs": {
      "source_key": "...", "mask_key": "...", "garment_key": "...", "garment_category": "top",
      "garment_color_profile": {"dominant": [{"rgb": [r,g,b], "share": 0.4}]},
      "identity": {"reference_keys": ["..."], "identity_strength": 0.7, "lora_path": null,
                   "lora_trigger": null, "lora_scale": 0.8, "model_code": "HM-XXXX"},
      "reference_keys": ["..."], "pose_preset": "walking"
    },
    "extra": {"operation": "outpaint", "expand": {...}, "scale": 2, "colors": [...], "view": "back", ...}
  },
  "config": {"nsfw_threshold": 0.6, "identity_min_similarity": 0.72, "garment_max_delta_e": 12.0,
             "visible_watermark": false}
}
```

### Result `meta`

```json
{"kind": "image|lora", "index": 0, "seed": 123, "width": 896, "height": 1152,
 "label": "optional e.g. colour name or view",
 "quality": {"nsfw_score": 0.01, "identity_similarity": 0.81, "garment": {"delta_e": 6.2, "passed": true},
             "flags": ["identity_drift"]}}
```

The API stores the file, creates a `generated_assets` row (images), thumbnails it, and links it to the
model / photoshoot / edit / product as appropriate. `kind: lora` stores the adapter and attaches it to
the model profile on `complete`.

### Job-type semantics

| job_type | inputs | output |
|---|---|---|
| `txt2img` | prompt | `num_images` images |
| `img2img`, `variation` | `source_key`, `strength` | images |
| `identity`, `photoshoot` | `identity`, optional `pose_preset` | images + `identity_similarity` QC |
| `tryon` | `garment_key`, `identity` **or** `source_key` (outfit replacement) | images + garment QC |
| `color_variation` | `source_key`, `extra.colors` | one image per colour (`label`=colour) |
| `inpaint`, `remove_object` | `source_key`, `mask_key` | images |
| `outpaint` | `source_key`, `extra.expand` | images |
| `remove_background`, `product_cutout` | `source_key` | RGBA PNG |
| `replace_background` | `source_key`, prompt/`extra.background` | images |
| `face_refine`, `restore`, `relight`, `upscale` | `source_key` (+ `extra.lighting` / `extra.scale`) | image |
| `lora_training` | `reference_keys`, `extra.steps/rank/learning_rate/trigger_word` | `lora` (.safetensors) |

Every output image must carry AI-generation labelling in its metadata, and must pass the output safety classifier
before upload; blocked outputs are **not** uploaded and the job reports `fail` with `blocked: true`.
