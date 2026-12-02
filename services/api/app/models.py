"""Relational schema. UUID primary keys, timestamps, foreign keys and indexes throughout."""
import enum
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.core.security import EncryptedString

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class TenantMixin(TimestampMixin):
    """Resources owned by a user inside an organization (tenant). All access checks are scoped by org_id."""

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)


# ---------------------------------------------------------------- enums
class JobStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    blocked = "blocked"  # rejected by moderation


class JobType(str, enum.Enum):
    txt2img = "txt2img"
    img2img = "img2img"
    identity = "identity"  # generation conditioned on a saved model identity
    photoshoot = "photoshoot"
    tryon = "tryon"
    inpaint = "inpaint"
    outpaint = "outpaint"
    remove_background = "remove_background"
    replace_background = "replace_background"
    remove_object = "remove_object"
    face_refine = "face_refine"
    restore = "restore"
    upscale = "upscale"
    relight = "relight"
    variation = "variation"
    color_variation = "color_variation"
    product_cutout = "product_cutout"
    lora_training = "lora_training"


class ModelStatus(str, enum.Enum):
    draft = "draft"
    active = "active"
    archived = "archived"


class Gender(str, enum.Enum):
    female = "female"
    male = "male"


# ---------------------------------------------------------------- auth / RBAC
role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column("role_id", Uuid, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", Uuid, ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)

user_roles = Table(
    "user_roles",
    Base.metadata,
    Column("user_id", Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", Uuid, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
)


class Permission(TimestampMixin, Base):
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    description: Mapped[str] = mapped_column(String(255), default="")


class Role(TimestampMixin, Base):
    __tablename__ = "roles"
    name: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    description: Mapped[str] = mapped_column(String(255), default="")
    daily_generation_quota: Mapped[int | None] = mapped_column(Integer)
    storage_quota_mb: Mapped[int | None] = mapped_column(Integer)
    permissions: Mapped[list[Permission]] = relationship(secondary=role_permissions, lazy="selectin")


class User(TimestampMixin, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    suspension_reason: Mapped[str | None] = mapped_column(String(500))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret: Mapped[str | None] = mapped_column(EncryptedString(512))
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    roles: Mapped[list[Role]] = relationship(secondary=user_roles, lazy="selectin")
    settings: Mapped["UserSettings | None"] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")

    @property
    def permission_codes(self) -> set[str]:
        return {p.code for r in self.roles for p in r.permissions}

    @property
    def role_names(self) -> list[str]:
        return [r.name for r in self.roles]


class UserSettings(TimestampMixin, Base):
    __tablename__ = "user_settings"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    theme: Mapped[str] = mapped_column(String(10), default="dark")
    default_candidates: Mapped[int] = mapped_column(Integer, default=4)
    default_resolution: Mapped[str] = mapped_column(String(20), default="1024x1024")
    advanced_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    preferences: Mapped[dict] = mapped_column(JSONType, default=dict)
    user: Mapped[User] = relationship(back_populates="settings")


class Subscription(TimestampMixin, Base):
    __tablename__ = "subscriptions"
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    org_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    plan: Mapped[str] = mapped_column(String(50), default="creator")
    billing_cycle: Mapped[str] = mapped_column(String(10), default="monthly")  # monthly | annual
    monthly_credits: Mapped[int] = mapped_column(Integer, default=0)
    seats: Mapped[int] = mapped_column(Integer, default=1)
    features: Mapped[list] = mapped_column(JSONType, default=list)
    provider: Mapped[str] = mapped_column(String(20), default="manual")  # manual | stripe
    provider_subscription_id: Mapped[str | None] = mapped_column(String(100), index=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    daily_generation_quota: Mapped[int | None] = mapped_column(Integer)
    storage_quota_mb: Mapped[int | None] = mapped_column(Integer)
    commercial_use: Mapped[bool] = mapped_column(Boolean, default=False)
    current_period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------- categories & model identities
class ModelCategory(TimestampMixin, Base):
    """Built-in (owner_id NULL) and user-defined model categories with generation presets."""

    __tablename__ = "model_categories"
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(80), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    prompt_template: Mapped[str] = mapped_column(Text, default="")
    negative_prompt: Mapped[str] = mapped_column(Text, default="")
    default_attributes: Mapped[dict] = mapped_column(JSONType, default=dict)
    __table_args__ = (UniqueConstraint("org_id", "slug", name="uq_category_org_slug"),)


class ModelProfile(TenantMixin, Base):
    __tablename__ = "model_profiles"
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_categories.id", ondelete="SET NULL"))
    model_code: Mapped[str] = mapped_column(String(20), unique=True, index=True)  # human-friendly unique model ID
    name: Mapped[str] = mapped_column(String(120))
    gender: Mapped[Gender] = mapped_column(Enum(Gender, native_enum=False))
    status: Mapped[ModelStatus] = mapped_column(Enum(ModelStatus, native_enum=False), default=ModelStatus.draft, index=True)
    attributes: Mapped[dict] = mapped_column(JSONType, default=dict)  # appearance attributes
    base_prompt: Mapped[str] = mapped_column(Text, default="")
    negative_prompt: Mapped[str] = mapped_column(Text, default="")
    seed: Mapped[int | None] = mapped_column(BigInteger)
    identity_strength: Mapped[float] = mapped_column(Float, default=0.7)
    lora_path: Mapped[str | None] = mapped_column(String(500))
    lora_trigger: Mapped[str | None] = mapped_column(String(50))
    lora_scale: Mapped[float] = mapped_column(Float, default=0.8)
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    is_private: Mapped[bool] = mapped_column(Boolean, default=True)
    cover_image_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    duplicated_from_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    tags: Mapped[list] = mapped_column(JSONType, default=list)
    is_favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_train: Mapped[bool] = mapped_column(Boolean, default=True)  # self-training identity (see services/autotrain)
    brand_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("brands.id", ondelete="SET NULL"), index=True)
    identity_report: Mapped[dict] = mapped_column(JSONType, default=dict)  # rolling identity-consistency stats
    references: Mapped[list["ModelIdentityReference"]] = relationship(back_populates="model", cascade="all, delete-orphan",
                                                                      order_by="ModelIdentityReference.created_at")
    versions: Mapped[list["ModelVersion"]] = relationship(back_populates="model", cascade="all, delete-orphan",
                                                          order_by="ModelVersion.version")


class ConsentRecord(TenantMixin, Base):
    """Documented consent for using a real person's likeness as a reference."""

    __tablename__ = "consent_records"
    subject_name: Mapped[str] = mapped_column(EncryptedString(1024))
    subject_contact: Mapped[str | None] = mapped_column(EncryptedString(1024))
    subject_is_adult: Mapped[bool] = mapped_column(Boolean, default=False)
    scope: Mapped[str] = mapped_column(Text, default="")
    document_key: Mapped[str | None] = mapped_column(String(500))  # signed release form in storage
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class ModelIdentityReference(TimestampMixin, Base):
    __tablename__ = "model_references"
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_profiles.id", ondelete="CASCADE"), index=True)
    storage_key: Mapped[str] = mapped_column(String(500))
    source: Mapped[str] = mapped_column(String(20), default="generated")  # generated | upload
    source_image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generated_assets.id", ondelete="SET NULL"))
    view: Mapped[str] = mapped_column(String(30), default="front")  # front, three_quarter, profile, full_body
    expression: Mapped[str] = mapped_column(String(30), default="neutral")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=True)
    real_person: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("consent_records.id", ondelete="RESTRICT"))
    face_embedding: Mapped[list | None] = mapped_column(JSONType)
    model: Mapped[ModelProfile] = relationship(back_populates="references")


class ModelVersion(TimestampMixin, Base):
    __tablename__ = "model_versions"
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_profiles.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSONType, default=dict)
    note: Mapped[str] = mapped_column(String(500), default="")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    model: Mapped[ModelProfile] = relationship(back_populates="versions")
    __table_args__ = (UniqueConstraint("model_id", "version", name="uq_model_version"),)


class ModelTrainingJob(TimestampMixin, Base):
    __tablename__ = "identity_training_jobs"
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_profiles.id", ondelete="CASCADE"), index=True)
    generation_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generation_jobs.id", ondelete="SET NULL"))
    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus, native_enum=False), default=JobStatus.queued)
    steps: Mapped[int] = mapped_column(Integer, default=1000)
    rank: Mapped[int] = mapped_column(Integer, default=16)
    learning_rate: Mapped[float] = mapped_column(Float, default=1e-4)
    trigger_word: Mapped[str] = mapped_column(String(50))
    output_path: Mapped[str | None] = mapped_column(String(500))
    metrics: Mapped[dict] = mapped_column(JSONType, default=dict)


# ---------------------------------------------------------------- projects & assets
class Project(TenantMixin, Base):
    __tablename__ = "projects"
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    archived: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    saved_settings: Mapped[dict] = mapped_column(JSONType, default=dict)
    tags: Mapped[list] = mapped_column(JSONType, default=list)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    revision_log: Mapped[list] = mapped_column(JSONType, default=list)


class ProjectFolder(TimestampMixin, Base):
    __tablename__ = "asset_folders"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("asset_folders.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))


class ProjectAsset(TimestampMixin, Base):
    __tablename__ = "project_assets"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    folder_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("asset_folders.id", ondelete="SET NULL"), index=True)
    image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generated_assets.id", ondelete="CASCADE"), index=True)
    upload_key: Mapped[str | None] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(30), default="image")  # image | upload
    tags: Mapped[list] = mapped_column(JSONType, default=list)
    note: Mapped[str] = mapped_column(Text, default="")


# ---------------------------------------------------------------- generation
class GenerationJob(TenantMixin, Base):
    __tablename__ = "generation_jobs"
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    model_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_profiles.id", ondelete="SET NULL"), index=True)
    photoshoot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("photoshoots.id", ondelete="SET NULL"), index=True)
    job_type: Mapped[JobType] = mapped_column(Enum(JobType, native_enum=False), index=True)
    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus, native_enum=False), default=JobStatus.queued, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=5)
    pool: Mapped[str] = mapped_column(String(20), default="image", index=True)  # image | edit | training | cpu
    execution_mode: Mapped[str] = mapped_column(String(20), default="auto")  # auto | local | cloud | private
    target_device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    quality_mode: Mapped[str] = mapped_column(String(20), default="balanced")  # fast | balanced | max_identity
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str] = mapped_column(String(500), default="")
    error: Mapped[str | None] = mapped_column(Text)
    worker_id: Mapped[str | None] = mapped_column(String(100))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict] = mapped_column(JSONType, default=dict)
    parameters: Mapped["GenerationParameters"] = relationship(uselist=False, cascade="all, delete-orphan", lazy="joined")
    __table_args__ = (Index("ix_jobs_queue", "status", "priority", "created_at"),)


class GenerationParameters(TimestampMixin, Base):
    __tablename__ = "generation_parameters"
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("generation_jobs.id", ondelete="CASCADE"), unique=True)
    prompt: Mapped[str] = mapped_column(Text, default="")
    negative_prompt: Mapped[str] = mapped_column(Text, default="")
    user_prompt: Mapped[str] = mapped_column(Text, default="")
    width: Mapped[int] = mapped_column(Integer, default=1024)
    height: Mapped[int] = mapped_column(Integer, default=1024)
    steps: Mapped[int] = mapped_column(Integer, default=30)
    guidance_scale: Mapped[float] = mapped_column(Float, default=6.0)
    seed: Mapped[int | None] = mapped_column(BigInteger)
    num_images: Mapped[int] = mapped_column(Integer, default=4)
    strength: Mapped[float | None] = mapped_column(Float)
    sampler: Mapped[str] = mapped_column(String(50), default="dpmpp_2m_karras")
    base_model: Mapped[str | None] = mapped_column(String(100))
    attributes: Mapped[dict] = mapped_column(JSONType, default=dict)
    inputs: Mapped[dict] = mapped_column(JSONType, default=dict)  # storage keys of source/mask/garment/reference images
    extra: Mapped[dict] = mapped_column(JSONType, default=dict)


class GeneratedImage(TenantMixin, Base):
    __tablename__ = "generated_assets"
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generation_jobs.id", ondelete="SET NULL"), index=True)
    model_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_profiles.id", ondelete="SET NULL"), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    parent_image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generated_assets.id", ondelete="SET NULL"))
    storage_key: Mapped[str] = mapped_column(String(500))
    thumbnail_key: Mapped[str | None] = mapped_column(String(500))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    seed: Mapped[int | None] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(30), default="image")  # image
    is_favorite: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_status: Mapped[str] = mapped_column(String(20), default="unreviewed")  # unreviewed | approved | rejected
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    quality: Mapped[dict] = mapped_column(JSONType, default=dict)  # QC scores: identity similarity, garment fidelity, safety
    tags: Mapped[list] = mapped_column(JSONType, default=list)
    meta: Mapped[dict] = mapped_column(JSONType, default=dict)


class ImageVariation(TimestampMixin, Base):
    __tablename__ = "image_variations"
    source_image_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("generated_assets.id", ondelete="CASCADE"), index=True)
    variation_image_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("generated_assets.id", ondelete="CASCADE"), index=True)
    variation_type: Mapped[str] = mapped_column(String(40))  # variation, color, angle, outfit
    params: Mapped[dict] = mapped_column(JSONType, default=dict)


class ImageEdit(TenantMixin, Base):
    __tablename__ = "image_edits"
    source_image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generated_assets.id", ondelete="SET NULL"), index=True)
    source_upload_key: Mapped[str | None] = mapped_column(String(500))
    result_image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generated_assets.id", ondelete="SET NULL"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generation_jobs.id", ondelete="SET NULL"))
    operation: Mapped[str] = mapped_column(String(40))
    mask_key: Mapped[str | None] = mapped_column(String(500))
    params: Mapped[dict] = mapped_column(JSONType, default=dict)


# ---------------------------------------------------------------- clothing & products
class Product(TenantMixin, Base):
    __tablename__ = "products"
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    sku: Mapped[str | None] = mapped_column(String(100), index=True)
    category: Mapped[str] = mapped_column(String(50), default="top")  # top, bottom, dress, outerwear, ethnic, jewellery, accessory, footwear
    image_key: Mapped[str] = mapped_column(String(500))
    cutout_key: Mapped[str | None] = mapped_column(String(500))
    extra_view_keys: Mapped[dict] = mapped_column(JSONType, default=dict)  # {"back": key, "side": key}
    color_profile: Mapped[dict] = mapped_column(JSONType, default=dict)
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSONType, default=list)


class Outfit(TenantMixin, Base):
    __tablename__ = "outfits"
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")  # textual outfit used in prompts
    product_ids: Mapped[list] = mapped_column(JSONType, default=list)
    style_tags: Mapped[list] = mapped_column(JSONType, default=list)


class Photoshoot(TenantMixin, Base):
    __tablename__ = "photoshoots"
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    model_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_profiles.id", ondelete="SET NULL"), index=True)
    outfit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("outfits.id", ondelete="SET NULL"))
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    scene: Mapped[str] = mapped_column(String(50))
    settings: Mapped[dict] = mapped_column(JSONType, default=dict)  # poses, camera, lens, lighting, dof, composition
    status: Mapped[str] = mapped_column(String(20), default="draft")


# ---------------------------------------------------------------- influencers
class Influencer(TenantMixin, Base):
    __tablename__ = "influencer_profiles"
    model_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_profiles.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="influencer", index=True)  # influencer | ambassador
    brand_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("brands.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    handle: Mapped[str | None] = mapped_column(String(60))
    bio: Mapped[str] = mapped_column(Text, default="")
    personality: Mapped[dict] = mapped_column(JSONType, default=dict)  # tone, traits, emoji_level, voice
    brand_positioning: Mapped[str] = mapped_column(Text, default="")
    visual_style: Mapped[dict] = mapped_column(JSONType, default=dict)
    content_themes: Mapped[list] = mapped_column(JSONType, default=list)
    hashtags: Mapped[list] = mapped_column(JSONType, default=list)
    disclosure_text: Mapped[str] = mapped_column(String(200), default="AI-generated virtual persona")


class Campaign(TenantMixin, Base):
    __tablename__ = "campaigns"
    influencer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("influencer_profiles.id", ondelete="SET NULL"), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    brand_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("brands.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    brand: Mapped[str] = mapped_column(String(200), default="")
    objective: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="planning", index=True)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    image_ids: Mapped[list] = mapped_column(JSONType, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")


class ContentCalendarEntry(TenantMixin, Base):
    __tablename__ = "content_calendar"
    influencer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("influencer_profiles.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), index=True)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    platform: Mapped[str] = mapped_column(String(30), default="instagram")
    title: Mapped[str] = mapped_column(String(200), default="")
    caption: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list] = mapped_column(JSONType, default=list)
    image_ids: Mapped[list] = mapped_column(JSONType, default=list)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | ready | published


# ---------------------------------------------------------------- usage, storage, audit, admin
class UsageRecord(TimestampMixin, Base):
    __tablename__ = "usage_records"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generation_jobs.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(40), index=True)
    credits: Mapped[int] = mapped_column(Integer, default=0)
    units: Mapped[int] = mapped_column(Integer, default=1)
    gpu_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    day: Mapped[date] = mapped_column(Date, index=True)
    __table_args__ = (Index("ix_usage_user_day", "user_id", "day"),)


class StorageRecord(TimestampMixin, Base):
    __tablename__ = "storage_records"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    storage_key: Mapped[str] = mapped_column(String(500), unique=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    content_type: Mapped[str] = mapped_column(String(100))
    purpose: Mapped[str] = mapped_column(String(40))  # generated, upload, reference, product, consent, lora
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)


class AuditLog(TimestampMixin, Base):
    __tablename__ = "audit_logs"
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    target_type: Mapped[str | None] = mapped_column(String(50))
    target_id: Mapped[str | None] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONType, default=dict)


class ErrorLog(TimestampMixin, Base):
    __tablename__ = "error_logs"
    source: Mapped[str] = mapped_column(String(50), index=True)  # api | worker
    level: Mapped[str] = mapped_column(String(20), default="error")
    message: Mapped[str] = mapped_column(Text)
    traceback: Mapped[str | None] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSONType, default=dict)


class AIModelVersion(TimestampMixin, Base):
    """Registry of inference weights with licence information; only approved entries may be activated."""

    __tablename__ = "model_registry"
    name: Mapped[str] = mapped_column(String(120))
    task: Mapped[str] = mapped_column(String(50), index=True)  # base, inpaint, identity, pose, segmentation, upscale...
    source: Mapped[str] = mapped_column(String(300))  # HF repo or path
    revision: Mapped[str | None] = mapped_column(String(100))
    version: Mapped[str] = mapped_column(String(50), default="1.0")
    architecture: Mapped[str] = mapped_column(String(80), default="")
    supported_tasks: Mapped[list] = mapped_column(JSONType, default=list)
    hardware: Mapped[dict] = mapped_column(JSONType, default=dict)  # {"min_vram_gb": 12, "recommended_vram_gb": 24}
    checksum_sha256: Mapped[str | None] = mapped_column(String(64))
    install_config: Mapped[dict] = mapped_column(JSONType, default=dict)
    license: Mapped[str] = mapped_column(String(100))
    license_url: Mapped[str | None] = mapped_column(String(300))
    commercial_use: Mapped[str] = mapped_column(String(20), default="review_required")  # allowed | restricted | prohibited | review_required
    license_reviewed_by: Mapped[str | None] = mapped_column(String(200))
    license_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    config: Mapped[dict] = mapped_column(JSONType, default=dict)
    __table_args__ = (UniqueConstraint("task", "name", name="uq_aimodel_task_name"),)


class SystemConfig(TimestampMixin, Base):
    __tablename__ = "system_config"
    key: Mapped[str] = mapped_column(String(100), unique=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSONType)
    description: Mapped[str] = mapped_column(String(300), default="")


class WorkerNode(TimestampMixin, Base):
    __tablename__ = "gpu_workers"
    worker_id: Mapped[str] = mapped_column(String(100), unique=True)
    hostname: Mapped[str] = mapped_column(String(200), default="")
    location: Mapped[str] = mapped_column(String(20), default="cloud")  # local | cloud | private
    pools: Mapped[list] = mapped_column(JSONType, default=list)
    status: Mapped[str] = mapped_column(String(20), default="online")  # online | draining | offline | unavailable
    status_detail: Mapped[str] = mapped_column(String(500), default="")
    org_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    loaded_models: Mapped[list] = mapped_column(JSONType, default=list)
    jobs_completed: Mapped[int] = mapped_column(Integer, default=0)
    jobs_failed: Mapped[int] = mapped_column(Integer, default=0)
    engine: Mapped[str] = mapped_column(String(30), default="diffusers")
    capabilities: Mapped[list] = mapped_column(JSONType, default=list)
    gpus: Mapped[list] = mapped_column(JSONType, default=list)  # [{name, util, mem_used, mem_total, temp}]
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    current_job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class BackupRecord(TimestampMixin, Base):
    __tablename__ = "backup_records"
    kind: Mapped[str] = mapped_column(String(20), default="database")
    status: Mapped[str] = mapped_column(String(20), default="requested")  # requested | running | completed | failed
    location: Mapped[str | None] = mapped_column(String(500))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    notes: Mapped[str] = mapped_column(Text, default="")


class ModerationEvent(TimestampMixin, Base):
    __tablename__ = "moderation_events"
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generation_jobs.id", ondelete="SET NULL"))
    stage: Mapped[str] = mapped_column(String(20))  # prompt | upload | output
    verdict: Mapped[str] = mapped_column(String(20))  # allowed | blocked | flagged
    reasons: Mapped[list] = mapped_column(JSONType, default=list)
    excerpt: Mapped[str] = mapped_column(Text, default="")


# ---------------------------------------------------------------- organizations / tenancy
class Organization(TimestampMixin, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    is_personal: Mapped[bool] = mapped_column(Boolean, default=False)
    plan: Mapped[str] = mapped_column(String(30), default="creator")  # creator | professional | business | enterprise
    is_suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    credit_balance: Mapped[int] = mapped_column(Integer, default=0)
    billing_customer_id: Mapped[str | None] = mapped_column(String(100), index=True)  # e.g. Stripe customer cus_...
    # Org policies: daily_generation_quota, storage_quota_mb, allowed_execution_modes, retention_days, require_mfa,
    # allow_real_person_references ...
    policies: Mapped[dict] = mapped_column(JSONType, default=dict)


class OrganizationMember(TimestampMixin, Base):
    __tablename__ = "organization_members"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="member")  # owner | admin | member | viewer
    team: Mapped[str | None] = mapped_column(String(100))
    __table_args__ = (UniqueConstraint("org_id", "user_id", name="uq_org_member"),)


class UserSession(TimestampMixin, Base):
    __tablename__ = "user_sessions"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    refresh_jti: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    ip_address: Mapped[str | None] = mapped_column(String(64))
    device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Device(TimestampMixin, Base):
    """A registered desktop installation / local GPU agent. Authenticates with a hashed device secret."""

    __tablename__ = "devices"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    platform: Mapped[str] = mapped_column(String(30), default="windows")
    app_version: Mapped[str] = mapped_column(String(30), default="")
    secret_hash: Mapped[str] = mapped_column(String(255))
    gpus: Mapped[list] = mapped_column(JSONType, default=list)
    agent_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class ApiKey(TimestampMixin, Base):
    __tablename__ = "api_keys"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    prefix: Mapped[str] = mapped_column(String(16), index=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)  # sha256 of the full key
    scopes: Mapped[list] = mapped_column(JSONType, default=list)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))  # job.succeeded, job.failed, consent.verified, security.alert ...
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class BillingTransaction(TimestampMixin, Base):
    __tablename__ = "billing_transactions"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(30))  # subscription | credit_purchase | credit_grant | usage | refund
    description: Mapped[str] = mapped_column(String(300), default="")
    amount_cents: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    credits: Mapped[int] = mapped_column(Integer, default=0)  # +grant / -consumption
    status: Mapped[str] = mapped_column(String(20), default="completed")
    provider_ref: Mapped[str | None] = mapped_column(String(200))  # payment-provider reference (pluggable)


class UsageQuota(TimestampMixin, Base):
    __tablename__ = "usage_quotas"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    metric: Mapped[str] = mapped_column(String(40))  # daily_units | storage_mb
    limit_value: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (UniqueConstraint("org_id", "user_id", "metric", name="uq_quota"),)


class Brand(TimestampMixin, Base):
    __tablename__ = "brands"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    # palette, typography notes, tone of voice, do/don't lists, styling rules, disclosure requirements
    guidelines: Mapped[dict] = mapped_column(JSONType, default=dict)
    logo_key: Mapped[str | None] = mapped_column(String(500))


class ModelLicense(TimestampMixin, Base):
    __tablename__ = "model_licenses"
    registry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_registry.id", ondelete="CASCADE"), index=True)
    license_name: Mapped[str] = mapped_column(String(150))
    license_url: Mapped[str | None] = mapped_column(String(300))
    commercial_use: Mapped[str] = mapped_column(String(20))
    restrictions: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str] = mapped_column(String(200))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    evidence: Mapped[str] = mapped_column(Text, default="")


class WorkerHeartbeat(TimestampMixin, Base):
    __tablename__ = "worker_heartbeats"
    worker_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("gpu_workers.id", ondelete="CASCADE"), index=True)
    gpus: Mapped[list] = mapped_column(JSONType, default=list)
    current_job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(20), default="online")


class AssetTag(TimestampMixin, Base):
    __tablename__ = "asset_tags"
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("generated_assets.id", ondelete="CASCADE"), index=True)
    tag: Mapped[str] = mapped_column(String(60), index=True)
    __table_args__ = (UniqueConstraint("asset_id", "tag", name="uq_asset_tag"),)


class GarmentAsset(TimestampMixin, Base):
    __tablename__ = "garment_assets"
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    view: Mapped[str] = mapped_column(String(20), default="front")  # front | back | side | detail
    kind: Mapped[str] = mapped_column(String(20), default="original")  # original | cutout | mask
    storage_key: Mapped[str] = mapped_column(String(500))
    color_profile: Mapped[dict] = mapped_column(JSONType, default=dict)
    placement: Mapped[dict] = mapped_column(JSONType, default=dict)  # {"region": "upper_body", "fit": "regular"}


class ContentReport(TimestampMixin, Base):
    """Misuse reports (impersonation, unsafe output, deceptive endorsement) for the moderation workflow."""

    __tablename__ = "content_reports"
    reporter_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generated_assets.id", ondelete="SET NULL"))
    model_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_profiles.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(String(40))
    details: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)  # open | actioned | dismissed
    resolution: Mapped[str] = mapped_column(Text, default="")


class PaymentEvent(TimestampMixin, Base):
    """Processed payment-provider webhook events (idempotency: each provider event is applied exactly once)."""

    __tablename__ = "payment_events"
    provider: Mapped[str] = mapped_column(String(20))
    event_id: Mapped[str] = mapped_column(String(100))
    event_type: Mapped[str] = mapped_column(String(80))
    org_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="SET NULL"), index=True)
    outcome: Mapped[str] = mapped_column(String(200), default="")
    __table_args__ = (UniqueConstraint("provider", "event_id", name="uq_payment_event"),)
