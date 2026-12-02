"""Request schemas (responses are serialised by app.serializers)."""
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.services.moderation import MAX_AGE_APPEARANCE, MIN_AGE_APPEARANCE


# ---------------------------------------------------------------- auth
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(default="", max_length=200)
    accept_terms: bool

    @field_validator("accept_terms")
    @classmethod
    def must_accept(cls, v):
        if not v:
            raise ValueError("You must accept the responsible-use terms")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=128)


class SettingsIn(BaseModel):
    theme: Literal["dark", "light"] | None = None
    default_candidates: int | None = Field(default=None, ge=1, le=8)
    default_resolution: str | None = None
    advanced_mode: bool | None = None
    preferences: dict | None = None
    full_name: str | None = None


# ---------------------------------------------------------------- model creation
class Appearance(BaseModel):
    """Structured appearance controls. Free-text values are allowed for flexibility."""

    age: int = Field(default=26, ge=MIN_AGE_APPEARANCE, le=MAX_AGE_APPEARANCE)
    regional_style: str | None = None  # e.g. "South Asian", "East Asian", "Scandinavian", "West African"
    skin_tone: str | None = None
    complexion: str | None = None
    face_shape: str | None = None
    facial_features: str | None = None
    eye_color: str | None = None
    expression: str | None = None
    hair_length: str | None = None
    hairstyle: str | None = None
    hair_color: str | None = None
    facial_hair: str | None = None
    body_build: str | None = None
    height: str | None = None
    clothing: str | None = None
    accessories: str | None = None
    makeup: str | None = None
    grooming: str | None = None
    photography_style: str | None = None
    lighting: str | None = None
    camera_angle: str | None = None
    lens: str | None = None
    framing: str | None = None
    depth_of_field: str | None = None
    composition: str | None = None
    pose: str | None = None
    background: str | None = None


class GenerationSettings(BaseModel):
    width: int = Field(default=896, ge=512, le=1536)
    height: int = Field(default=1152, ge=512, le=1536)
    steps: int = Field(default=30, ge=10, le=80)
    guidance_scale: float = Field(default=6.0, ge=1.0, le=15.0)
    seed: int | None = Field(default=None, ge=0, le=2**32 - 1)
    num_images: int = Field(default=4, ge=1, le=8)

    @field_validator("width", "height")
    @classmethod
    def multiple_of_8(cls, v):
        return v - v % 8


class CreateModelGenerationIn(BaseModel):
    gender: Literal["female", "male"]
    category_id: uuid.UUID | None = None
    appearance: Appearance = Appearance()
    prompt: str = Field(default="", max_length=2000)
    negative_prompt: str = Field(default="", max_length=1000)
    settings: GenerationSettings = GenerationSettings()
    project_id: uuid.UUID | None = None


class RefineIn(BaseModel):
    image_id: uuid.UUID
    prompt: str = Field(default="", max_length=2000)
    strength: float = Field(default=0.45, ge=0.05, le=0.95)
    num_images: int = Field(default=4, ge=1, le=8)


class SaveModelIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    image_ids: list[uuid.UUID] = Field(min_length=1, max_length=12)
    primary_image_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    tags: list[str] = []


class ModelUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    attributes: dict | None = None
    base_prompt: str | None = None
    negative_prompt: str | None = None
    identity_strength: float | None = Field(default=None, ge=0.0, le=1.0)
    lora_scale: float | None = Field(default=None, ge=0.0, le=1.5)
    tags: list[str] | None = None
    is_favorite: bool | None = None
    auto_train: bool | None = None
    note: str = ""


class ReferenceFromImageIn(BaseModel):
    image_id: uuid.UUID
    view: str = "front"
    expression: str = "neutral"
    is_primary: bool = False


class IdentityGenerateIn(BaseModel):
    prompt: str = Field(default="", max_length=2000)
    appearance_overrides: dict = {}
    scene: str | None = None
    pose: str | None = None
    settings: GenerationSettings = GenerationSettings()
    identity_strength: float | None = Field(default=None, ge=0.0, le=1.0)
    use_lora: bool = True
    project_id: uuid.UUID | None = None


class ReferenceSetIn(BaseModel):
    """Generate a standard set of angles/expressions for the identity reference library."""

    views: list[str] = ["front", "three_quarter", "profile", "full_body"]
    expressions: list[str] = ["neutral", "smile"]


class TrainLoraIn(BaseModel):
    steps: int = Field(default=1200, ge=200, le=6000)
    rank: int = Field(default=16, ge=4, le=128)
    learning_rate: float = Field(default=1e-4, gt=0, le=1e-2)
    trigger_word: str | None = Field(default=None, pattern=r"^[a-z0-9_]{3,30}$")


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    prompt_template: str = Field(default="", max_length=2000)
    negative_prompt: str = Field(default="", max_length=1000)
    default_attributes: dict = {}


class ConsentIn(BaseModel):
    subject_name: str = Field(min_length=2, max_length=200)
    subject_contact: str | None = Field(default=None, max_length=300)
    subject_is_adult: bool
    scope: str = Field(min_length=10, max_length=4000)
    expires_at: datetime | None = None


# ---------------------------------------------------------------- photoshoots
class PhotoshootIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    model_id: uuid.UUID
    scene: str
    project_id: uuid.UUID | None = None
    outfit_id: uuid.UUID | None = None
    campaign_id: uuid.UUID | None = None
    outfit_text: str | None = Field(default=None, max_length=500)
    poses: list[str] = Field(default=["standing_front"], min_length=1, max_length=12)
    camera_angle: str = "eye_level"
    framing: str = "three_quarter"
    lens: str = "85mm"
    lighting: str = "softbox"
    depth_of_field: str = "shallow"
    composition: str = "rule_of_thirds"
    extra_prompt: str = Field(default="", max_length=1000)
    images_per_pose: int = Field(default=2, ge=1, le=4)
    settings: GenerationSettings = GenerationSettings()


# ---------------------------------------------------------------- products
class ProductUpdateIn(BaseModel):
    name: str | None = None
    sku: str | None = None
    category: str | None = None
    description: str | None = None
    tags: list[str] | None = None


class TryOnIn(BaseModel):
    product_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    model_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)
    views: list[Literal["front", "back", "side"]] = ["front"]
    scene: str = "studio"
    background: str = "seamless light grey"
    preserve_strength: float = Field(default=0.85, ge=0.3, le=1.0)
    images_per_view: int = Field(default=1, ge=1, le=4)
    extra_prompt: str = Field(default="", max_length=500)
    project_id: uuid.UUID | None = None


class ColorVariationIn(BaseModel):
    image_id: uuid.UUID
    colors: list[str] = Field(min_length=1, max_length=8)
    garment_prompt: str = Field(default="garment", max_length=200)


class OutfitIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    product_ids: list[uuid.UUID] = []
    style_tags: list[str] = []


# ---------------------------------------------------------------- editing
EditOp = Literal["inpaint", "outpaint", "remove_background", "replace_background", "remove_object", "face_refine",
                 "restore", "upscale", "relight", "variation", "img2img"]


class EditIn(BaseModel):
    operation: EditOp
    image_id: uuid.UUID | None = None
    upload_key: str | None = None
    mask_key: str | None = None
    prompt: str = Field(default="", max_length=2000)
    negative_prompt: str = Field(default="", max_length=1000)
    strength: float = Field(default=0.75, ge=0.05, le=1.0)
    num_images: int = Field(default=1, ge=1, le=4)
    scale: int = Field(default=2, ge=2, le=4)  # upscale
    steps: int = Field(default=30, ge=4, le=80)  # denoising steps (speed vs quality)
    expand: dict = Field(default_factory=lambda: {"left": 0, "right": 0, "top": 0, "bottom": 0})  # outpaint px
    background: str | None = None  # replace_background prompt
    lighting: str | None = None  # relight preset
    seed: int | None = None


# ---------------------------------------------------------------- projects
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    tags: list[str] = []
    saved_settings: dict = {}


class ProjectUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = None
    tags: list[str] | None = None
    saved_settings: dict | None = None
    archived: bool | None = None


class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    parent_id: uuid.UUID | None = None


class AssetIn(BaseModel):
    image_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    folder_id: uuid.UUID | None = None
    tags: list[str] = []


class AssetUpdateIn(BaseModel):
    folder_id: uuid.UUID | None = None
    tags: list[str] | None = None
    note: str | None = None
    clear_folder: bool = False


class ImageUpdateIn(BaseModel):
    is_favorite: bool | None = None
    review_status: Literal["unreviewed", "approved", "rejected"] | None = None
    tags: list[str] | None = None
    project_id: uuid.UUID | None = None


class ExportIn(BaseModel):
    image_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    format: Literal["png", "jpeg", "webp"] = "png"
    include_metadata: bool = True


# ---------------------------------------------------------------- influencers
class InfluencerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    model_id: uuid.UUID | None = None
    handle: str | None = Field(default=None, max_length=60)
    bio: str = ""
    personality: dict = {}
    brand_positioning: str = ""
    visual_style: dict = {}
    content_themes: list[str] = []
    hashtags: list[str] = []


class InfluencerUpdateIn(InfluencerIn):
    name: str | None = None  # type: ignore[assignment]


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    influencer_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    brand: str = ""
    objective: str = ""
    status: Literal["planning", "active", "completed", "paused"] = "planning"
    start_date: date | None = None
    end_date: date | None = None
    notes: str = ""
    image_ids: list[uuid.UUID] = []


class CalendarEntryIn(BaseModel):
    influencer_id: uuid.UUID
    campaign_id: uuid.UUID | None = None
    scheduled_for: datetime
    platform: str = "instagram"
    title: str = ""
    caption: str = ""
    hashtags: list[str] = []
    image_ids: list[uuid.UUID] = []
    status: Literal["draft", "ready", "published"] = "draft"


class CaptionIn(BaseModel):
    topic: str = Field(min_length=1, max_length=300)
    image_id: uuid.UUID | None = None
    platform: str = "instagram"
    count: int = Field(default=3, ge=1, le=6)
    call_to_action: str | None = None


# ---------------------------------------------------------------- admin
class AdminUserUpdateIn(BaseModel):
    full_name: str | None = None
    is_active: bool | None = None
    roles: list[str] | None = None


class SuspendIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class RoleIn(BaseModel):
    name: str = Field(min_length=2, max_length=50, pattern=r"^[a-z0-9_-]+$")
    description: str = ""
    permissions: list[str] = []
    daily_generation_quota: int | None = Field(default=None, ge=0)
    storage_quota_mb: int | None = Field(default=None, ge=0)


class SubscriptionIn(BaseModel):
    plan: str
    daily_generation_quota: int | None = Field(default=None, ge=0)
    storage_quota_mb: int | None = Field(default=None, ge=0)
    commercial_use: bool = False


class ConfigUpdateIn(BaseModel):
    value: dict | list | str | int | float | bool | None


class AIModelIn(BaseModel):
    name: str
    task: str
    source: str
    revision: str | None = None
    license: str
    license_url: str | None = None
    commercial_use: Literal["allowed", "restricted", "prohibited", "review_required"] = "review_required"
    config: dict = {}


class AIModelUpdateIn(BaseModel):
    is_active: bool | None = None
    commercial_use: Literal["allowed", "restricted", "prohibited", "review_required"] | None = None
    license: str | None = None
    license_reviewed_by: str | None = None
    config: dict | None = None
    revision: str | None = None


class JobPriorityIn(BaseModel):
    priority: int = Field(ge=0, le=10)


# ---------------------------------------------------------------- worker (internal)
class WorkerClaimIn(BaseModel):
    worker_id: str = Field(max_length=100)
    capabilities: list[str]


class WorkerProgressIn(BaseModel):
    progress: float = Field(ge=0, le=1)
    message: str = ""


class WorkerCompleteIn(BaseModel):
    result: dict = {}
    gpu_seconds: float = 0.0


class WorkerFailIn(BaseModel):
    error: str
    traceback: str | None = None
    retryable: bool = False
    blocked: bool = False


class WorkerHeartbeatIn(BaseModel):
    worker_id: str
    hostname: str = ""
    engine: str = "diffusers"
    capabilities: list[str] = []
    gpus: list[dict] = []
    current_job_id: uuid.UUID | None = None
