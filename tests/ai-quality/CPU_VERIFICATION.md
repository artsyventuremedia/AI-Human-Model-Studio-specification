# CPU real-output verification: COMPLETED

- **Date:** 2026-12-02
- **Host:** Windows 11, Intel Iris Xe (no NVIDIA GPU), 31.7 GB RAM
- **Stack:** torch 2.15.0+cpu, diffusers 0.43.0
- **Script:** `tests/ai-quality/cpu_verify.py`. It uses the licence-gated installer, then the production
  `ims_ai.generation.ImageGenerator`. Nothing is mocked.

## Result

| | |
|---|---|
| Model | `sd15-dev`: `stable-diffusion-v1-5/stable-diffusion-v1-5`, CreativeML Open RAIL-M, commercial use allowed |
| Install | Licence-gated installer, safetensors only. SHA-256 recorded: `7028d75f…cb4d`. Took 48 min over a ~1 MB/s connection. |
| Generation | 512×512, 20 steps, seed 1234, CPU. Load 14.6 s, generate 502.9 s. |
| Output | [`cpu_verification.png`](cpu_verification.png): a photorealistic corporate portrait of an adult woman matching the prompt |
| Labels | PNG text `ai_generated=true`, `generator`, `digital_source_type` (IPTC *trainedAlgorithmicMedia*), XMP packet |

Metadata is in `cpu_verification.json`.

## What this proves, and what it doesn't
* **Proven:** the production install, load, generate and label path produces real photorealistic output.
* **Not proven:** SDXL quality, identity conditioning (IP-Adapter weights not installed), try-on and
  LoRA training. Those still need a GPU host.
* **CPU speed:** about 25 s per step at 512². CPU is for verification only; production targets NVIDIA GPUs.
