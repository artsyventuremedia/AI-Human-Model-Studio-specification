"""Application configuration loaded from environment variables (prefix IMS_)."""
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="IMS_", env_file=".env", extra="ignore")

    app_name: str = "AI Human Model Studio"
    environment: Literal["development", "test", "production"] = "development"
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:8080"]

    # Database / cache
    database_url: str = "postgresql+psycopg://ims:ims@localhost:5432/ims"
    redis_url: str | None = "redis://localhost:6379/0"
    celery_broker_url: str | None = None  # defaults to redis_url
    local_llm_url: str | None = None  # optional self-hosted OpenAI-compatible LLM for captions

    # Security
    secret_key: str = Field(default="change-me-in-production-please-32+chars", min_length=16)
    # Fernet key (urlsafe base64, 32 bytes) for field-level encryption. Generated if empty in dev.
    encryption_key: str = ""
    access_token_minutes: int = 30
    refresh_token_days: int = 14
    worker_token: str = "change-me-worker-token"
    allow_registration: bool = True

    # Storage
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_path: str = "./data/storage"
    s3_endpoint_url: str | None = None
    s3_bucket: str = "ims-assets"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_region: str = "us-east-1"
    public_base_url: str = "http://localhost:8000"

    # Uploads
    max_upload_mb: int = 25
    max_image_pixels: int = 64_000_000

    # Payments: "manual" (admin marks invoices paid) or "stripe" (Checkout + webhooks).
    payment_provider: str = "manual"
    stripe_secret_key: str | None = None  # sk_live_... / sk_test_...
    stripe_webhook_secret: str | None = None  # whsec_...
    # JSON map of Stripe Price IDs: {"creator:monthly": "price_...", "professional:annual": "price_...",
    #                                "credits:small": "price_...", ...}
    stripe_prices: dict = {}
    stripe_api_base: str = "https://api.stripe.com/v1"

    # Malware scanning (ClamAV clamd). Disabled when host is empty; fail-closed when configured.
    clamav_host: str | None = None
    clamav_port: int = 3310
    clamav_timeout: float = 30.0

    # Rate limits & quotas
    rate_limit_per_minute: int = 600  # general API reads/writes per user (SPA polling + multiple tabs)
    generation_rate_limit_per_minute: int = 20
    login_rate_limit_per_minute: int = 20  # per client IP
    register_rate_limit_per_hour: int = 10  # per client IP
    default_daily_generation_quota: int = 200
    default_storage_quota_mb: int = 10_240

    # Responsible use
    visible_ai_watermark: bool = False
    require_consent_for_real_person: bool = True

    # Bootstrap admin
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
