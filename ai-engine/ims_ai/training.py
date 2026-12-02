"""Identity LoRA training on SDXL (DreamBooth-style, UNet attention LoRA via PEFT). Writes .safetensors."""
from __future__ import annotations

import logging
import os
import random
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

from ims_ai.common import ProgressFn, noop_progress
from ims_ai.errors import Cancelled, EngineUnavailable

log = logging.getLogger("ims_ai.training")


class LoraTrainer:
    def __init__(self, runtime, registry, generator):
        self.rt, self.reg, self.gen = runtime, registry, generator

    def train(self, references: list[Image.Image], *, trigger_word: str, gender: str, steps: int = 1200, rank: int = 16,
              learning_rate: float = 1e-4, resolution: int = 1024, seed: int = 42,
              progress: ProgressFn = noop_progress) -> dict:
        self.rt.require()
        if self.rt.device != "cuda":
            raise EngineUnavailable("LoRA training requires a CUDA GPU (24 GB+ VRAM recommended)")
        if not self.gen.is_xl:
            raise EngineUnavailable("LoRA training targets the SDXL base model, which is not installed")
        if len(references) < 4:
            raise EngineUnavailable("At least 4 reference images are required")
        torch = self.rt.torch
        from diffusers import DDPMScheduler
        from diffusers.utils import convert_state_dict_to_diffusers
        from peft import LoraConfig
        from peft.utils import get_peft_model_state_dict

        # Free resident inference pipelines; training needs the memory.
        for key in list(self.rt.loaded()):
            self.rt.evict(key)
        from diffusers import StableDiffusionXLPipeline

        entry = self.gen.base_entry()
        pipe = StableDiffusionXLPipeline.from_pretrained(str(entry.path), torch_dtype=torch.float16, use_safetensors=True,
                                                         variant=entry.install_config.get("variant"))
        pipe.to("cuda")
        unet, vae = pipe.unet, pipe.vae
        vae.to(dtype=torch.float32)
        unet.requires_grad_(False)
        vae.requires_grad_(False)
        pipe.text_encoder.requires_grad_(False)
        pipe.text_encoder_2.requires_grad_(False)
        unet.add_adapter(LoraConfig(r=rank, lora_alpha=rank, init_lora_weights="gaussian",
                                    target_modules=["to_k", "to_q", "to_v", "to_out.0"]))
        params = [p for p in unet.parameters() if p.requires_grad]
        for p in params:
            p.data = p.data.float()
        unet.enable_gradient_checkpointing()
        opt = torch.optim.AdamW(params, lr=learning_rate, weight_decay=1e-2)
        noise_sched = DDPMScheduler.from_pretrained(str(entry.path), subfolder="scheduler")
        caption = f"a photo of {trigger_word} {'woman' if gender == 'female' else 'man'}"

        with torch.no_grad():
            pe, _, ppe, _ = pipe.encode_prompt(caption, device="cuda", do_classifier_free_guidance=False)
            latents = []
            for img in references:
                for flip in (False, True):
                    im = ImageOps.fit(img.convert("RGB"), (resolution, resolution), Image.LANCZOS)
                    if flip:
                        im = ImageOps.mirror(im)
                    t = torch.from_numpy(__import__("numpy").asarray(im)).permute(2, 0, 1).float() / 127.5 - 1
                    latents.append(vae.encode(t[None].cuda()).latent_dist.sample() * vae.config.scaling_factor)
        add_time_ids = torch.tensor([[resolution, resolution, 0, 0, resolution, resolution]], device="cuda",
                                    dtype=torch.float16)
        rng = random.Random(seed)
        torch.manual_seed(seed)
        unet.train()
        losses = []
        for step in range(steps):
            lat = rng.choice(latents).half()
            noise = torch.randn_like(lat)
            t = torch.randint(0, noise_sched.config.num_train_timesteps, (1,), device="cuda").long()
            noisy = noise_sched.add_noise(lat, noise, t)
            with torch.autocast("cuda", dtype=torch.float16):
                pred = unet(noisy, t, encoder_hidden_states=pe,
                            added_cond_kwargs={"text_embeds": ppe, "time_ids": add_time_ids}).sample
            loss = torch.nn.functional.mse_loss(pred.float(), noise.float())
            loss.backward()
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            opt.zero_grad(set_to_none=True)
            losses.append(float(loss))
            if step % 10 == 0 and progress(step / steps * 0.97, f"Training step {step}/{steps} loss {loss:.4f}"):
                raise Cancelled("cancelled by user")
        out_dir = Path(tempfile.mkdtemp(prefix="ims_lora_"))
        lora_state = convert_state_dict_to_diffusers(get_peft_model_state_dict(unet))
        StableDiffusionXLPipeline.save_lora_weights(out_dir, unet_lora_layers=lora_state, safe_serialization=True)
        path = out_dir / "pytorch_lora_weights.safetensors"
        del pipe, unet, vae, opt
        torch.cuda.empty_cache()
        progress(0.99, "Saving adapter")
        return {"path": str(path), "size": os.path.getsize(path), "final_loss": sum(losses[-50:]) / max(1, len(losses[-50:])),
                "steps": steps, "rank": rank, "trigger_word": trigger_word}
