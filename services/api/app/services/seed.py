"""Idempotent seeding of roles, permissions, built-in categories, AI model registry and system config."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.models import AIModelVersion, ModelCategory, Permission, Role, SystemConfig, User, UserSettings
from app.services.presets import BUILTIN_CATEGORIES

PERMISSIONS = {
    "*": "Superuser (all permissions)",
    "studio:use": "Create models, generate and edit images",
    "training:use": "Train model-specific LoRA adapters",
    "influencer:use": "Manage virtual influencers and campaigns",
    "admin:users": "Manage users, roles and suspensions",
    "admin:jobs": "Monitor and manage generation jobs and queue",
    "admin:system": "System configuration, workers, storage and backups",
    "admin:ai_models": "Manage AI model versions and licence records",
    "admin:audit": "View audit, moderation and error logs",
    "consent:verify": "Verify real-person consent records",
}

ROLES = {
    "admin": {"perms": ["*"], "quota": None, "storage": None, "desc": "Full administrative access"},
    "moderator": {"perms": ["studio:use", "admin:jobs", "admin:audit", "consent:verify"], "quota": 500, "storage": 20480,
                  "desc": "Trust & safety"},
    "creator": {"perms": ["studio:use", "training:use", "influencer:use"], "quota": 300, "storage": 20480,
                "desc": "Professional creator"},
    "basic": {"perms": ["studio:use", "influencer:use"], "quota": 100, "storage": 5120, "desc": "Default role for new users"},
}

# Default inference weights. Licence fields are a starting point and MUST be re-verified by your legal team
# before production use; entries marked review_required are not activated automatically.
AI_MODELS = [
    dict(name="SDXL Base 1.0", task="base", source="stabilityai/stable-diffusion-xl-base-1.0",
         license="CreativeML Open RAIL++-M", license_url="https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/blob/main/LICENSE.md",
         commercial_use="allowed", is_active=True, config={"use_restrictions": "RAIL use-based restrictions apply"}),
    dict(name="SDXL Inpainting 0.1", task="inpaint", source="diffusers/stable-diffusion-xl-1.0-inpainting-0.1",
         license="CreativeML Open RAIL++-M", commercial_use="allowed", is_active=True),
    dict(name="IP-Adapter Plus Face SDXL", task="identity", source="h94/IP-Adapter",
         license="Apache-2.0", license_url="https://huggingface.co/h94/IP-Adapter", commercial_use="allowed", is_active=True,
         config={"subfolder": "sdxl_models", "weight_name": "ip-adapter-plus-face_sdxl_vit-h.safetensors",
                 "image_encoder_subfolder": "models/image_encoder"}),
    dict(name="IP-Adapter Plus SDXL (garment/style)", task="garment", source="h94/IP-Adapter",
         license="Apache-2.0", commercial_use="allowed", is_active=True,
         config={"subfolder": "sdxl_models", "weight_name": "ip-adapter-plus_sdxl_vit-h.safetensors"}),
    dict(name="ControlNet OpenPose SDXL", task="pose", source="thibaud/controlnet-openpose-sdxl-1.0",
         license="see model card", commercial_use="review_required", is_active=False),
    dict(name="OpenPose annotator (controlnet_aux)", task="pose_detector", source="lllyasviel/Annotators",
         license="Apache-2.0 (code) / check weights", commercial_use="review_required", is_active=False),
    dict(name="rembg u2net", task="segmentation", source="u2net", license="Apache-2.0", commercial_use="allowed", is_active=True),
    dict(name="Real-ESRGAN x4plus", task="upscale", source="xinntao/Real-ESRGAN", license="BSD-3-Clause",
         commercial_use="allowed", is_active=True),
    dict(name="SD x4 Upscaler", task="upscale_diffusion", source="stabilityai/stable-diffusion-x4-upscaler",
         license="CreativeML Open RAIL++-M", commercial_use="allowed", is_active=False),
    dict(name="Falconsai NSFW image detector", task="safety", source="Falconsai/nsfw_image_detection",
         license="Apache-2.0", commercial_use="allowed", is_active=True),
    dict(name="InsightFace antelopev2 (face embedding)", task="face_embedding", source="insightface/antelopev2",
         license="Non-commercial research only", commercial_use="prohibited", is_active=False,
         config={"note": "Do NOT enable for commercial deployments; use a commercially-licensed face embedder"}),
    dict(name="CLIP ViT-H face crop similarity", task="face_similarity", source="laion/CLIP-ViT-H-14-laion2B-s32B-b79K",
         license="MIT", commercial_use="allowed", is_active=True,
         config={"note": "Approximate identity similarity using CLIP embeddings of detected face crops"}),
]

def _registry_file():
    """ai-engine/model-registry/models.yaml is the single source of truth (copied into the API image)."""
    import os
    from pathlib import Path

    here = Path(__file__).resolve()
    # Repo checkout: <root>/services/api/app/services/seed.py ; container image: /app/app/services/seed.py
    candidates = [os.environ.get("IMS_MODEL_REGISTRY_FILE"), Path("/app/model-registry/models.yaml")]
    candidates += [p / "ai-engine" / "model-registry" / "models.yaml" for p in here.parents]
    return next((Path(c) for c in candidates if c and Path(c).exists()), None)


def registry_entries() -> list[dict]:
    """Model registry rows from the engine's YAML; falls back to the built-in AI_MODELS list."""
    path = _registry_file()
    if path is None:
        return AI_MODELS
    import yaml

    out = []
    for e in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("models", []):
        out.append(dict(
            name=e["name"], task=e["task"], source=e.get("source") or "", revision=e.get("revision"),
            version=str(e.get("version", "1.0")), architecture=e.get("architecture", ""),
            supported_tasks=e.get("supported_tasks", []), hardware=e.get("hardware", {}),
            checksum_sha256=e.get("checksum_sha256"), install_config=e.get("install_config", {}),
            license=e.get("license", ""), license_url=e.get("license_url"),
            commercial_use=e.get("commercial_use", "review_required"),
            license_reviewed_by=e.get("reviewed_by"),
            # Engineering-approved, commercially allowed entries start active; everything else needs admin review.
            is_active=bool(e.get("approved")) and e.get("commercial_use") == "allowed",
            config={"notes": e.get("notes", "")}))
    return out


SYSTEM_CONFIG = {
    "generation.max_candidates": (8, "Maximum candidates per generation request"),
    "generation.max_resolution": (1536, "Maximum width/height in pixels"),
    "generation.default_steps": (30, "Default diffusion steps"),
    "moderation.output_nsfw_threshold": (0.6, "Worker blocks outputs above this NSFW score"),
    "qc.identity_min_similarity": (0.72, "Flag identity drift below this similarity"),
    "qc.garment_max_delta_e": (12.0, "Flag garment colour drift above this CIEDE2000 delta"),
    "labels.visible_watermark": (False, "Burn a visible 'AI-generated' label into exports"),
    "maintenance.read_only": (False, "Pause new generation requests"),
}


def seed(db: Session) -> None:
    perms = {p.code: p for p in db.scalars(select(Permission)).all()}
    for code, desc in PERMISSIONS.items():
        if code not in perms:
            perms[code] = Permission(code=code, description=desc)
            db.add(perms[code])
    db.flush()
    for name, spec in ROLES.items():
        role = db.scalar(select(Role).where(Role.name == name))
        if role is None:
            role = Role(name=name, description=spec["desc"], daily_generation_quota=spec["quota"],
                        storage_quota_mb=spec["storage"], permissions=[perms[c] for c in spec["perms"]])
            db.add(role)
    for cat in BUILTIN_CATEGORIES:
        if db.scalar(select(ModelCategory).where(ModelCategory.slug == cat["slug"], ModelCategory.owner_id.is_(None))) is None:
            db.add(ModelCategory(owner_id=None, is_builtin=True, **cat))
    for m in registry_entries():
        if db.scalar(select(AIModelVersion).where(AIModelVersion.task == m["task"], AIModelVersion.name == m["name"])) is None:
            db.add(AIModelVersion(**m))
    for key, (value, desc) in SYSTEM_CONFIG.items():
        if db.scalar(select(SystemConfig).where(SystemConfig.key == key)) is None:
            db.add(SystemConfig(key=key, value=value, description=desc))
    db.flush()

    s = get_settings()
    if s.bootstrap_admin_email and s.bootstrap_admin_password:
        if db.scalar(select(User).where(User.email == s.bootstrap_admin_email.lower())) is None:
            from app.api.auth import create_personal_org

            admin_role = db.scalar(select(Role).where(Role.name == "admin"))
            admin = User(email=s.bootstrap_admin_email.lower(), password_hash=hash_password(s.bootstrap_admin_password),
                         full_name="Administrator", roles=[admin_role], settings=UserSettings(), is_platform_admin=True)
            db.add(admin)
            db.flush()
            create_personal_org(db, admin, plan="enterprise")
    db.commit()


def get_config(db: Session, key: str, default=None):
    row = db.scalar(select(SystemConfig).where(SystemConfig.key == key))
    return default if row is None else row.value
