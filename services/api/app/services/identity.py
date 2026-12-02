"""Identity helpers: model IDs, version snapshots, conditioning payloads, consent enforcement."""
import secrets
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ConsentRecord, ModelCategory, ModelProfile, ModelVersion, User
from app.services.prompts import build_prompt

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_model_code(db: Session) -> str:
    while True:
        code = "HM-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))
        if db.scalar(select(ModelProfile.id).where(ModelProfile.model_code == code)) is None:
            return code


def snapshot(m: ModelProfile) -> dict:
    return {
        "name": m.name, "attributes": m.attributes, "base_prompt": m.base_prompt, "negative_prompt": m.negative_prompt,
        "seed": m.seed, "identity_strength": m.identity_strength, "lora_path": m.lora_path, "lora_trigger": m.lora_trigger,
        "lora_scale": m.lora_scale, "tags": m.tags,
        "reference_keys": [r.storage_key for r in m.references if r.approved],
        "primary_reference": next((r.storage_key for r in m.references if r.is_primary), None),
    }


def bump_version(db: Session, m: ModelProfile, user: User, note: str) -> ModelVersion:
    m.current_version += 1
    v = ModelVersion(model_id=m.id, version=m.current_version, snapshot=snapshot(m), note=note, created_by_id=user.id)
    db.add(v)
    return v


def conditioning(m: ModelProfile, *, identity_strength: float | None = None, use_lora: bool = True) -> dict:
    refs = [r for r in m.references if r.approved]
    if not refs:
        raise HTTPException(409, "Model has no approved identity reference images")
    refs.sort(key=lambda r: (not r.is_primary, r.created_at))
    return {
        "reference_keys": [r.storage_key for r in refs[:4]],
        "identity_strength": identity_strength if identity_strength is not None else m.identity_strength,
        "lora_path": m.lora_path if use_lora else None,
        "lora_trigger": m.lora_trigger if use_lora and m.lora_path else None,
        "lora_scale": m.lora_scale,
        "model_code": m.model_code,
    }


def model_prompt(db: Session, m: ModelProfile, *, overrides: dict | None = None, user_prompt: str = "",
                 scene: str | None = None, use_lora: bool = True, extra_negative: str = "") -> tuple[str, str, dict]:
    attrs = {**(m.attributes or {}), **{k: v for k, v in (overrides or {}).items() if v not in (None, "")}}
    cat = db.get(ModelCategory, m.category_id) if m.category_id else None
    prompt, negative = build_prompt(
        attrs, gender=m.gender.value, user_prompt=user_prompt, base_prompt=m.base_prompt,
        category_template=cat.prompt_template if cat else "",
        category_negative=", ".join(x for x in [cat.negative_prompt if cat else "", m.negative_prompt] if x),
        lora_trigger=m.lora_trigger if use_lora and m.lora_path else None, scene=scene, extra_negative=extra_negative)
    return prompt, negative, attrs


def assert_consent_valid(db: Session, user: User, consent_id) -> ConsentRecord:
    if consent_id is None:
        raise HTTPException(422, "Real-person reference images require a verified consent record (consent_id)")
    c = db.get(ConsentRecord, consent_id)
    if c is None or c.org_id != user.org_id:
        raise HTTPException(404, "Consent record not found")
    if not c.subject_is_adult:
        raise HTTPException(422, "Consent subject must be an adult")
    if c.revoked:
        raise HTTPException(422, "Consent has been revoked")
    if c.expires_at and c.expires_at.replace(tzinfo=UTC) < datetime.now(UTC):
        raise HTTPException(422, "Consent has expired")
    if get_settings().require_consent_for_real_person and not c.verified:
        raise HTTPException(422, "Consent record is pending verification by a moderator")
    return c


def assert_model_usable(db: Session, m: ModelProfile) -> None:
    """Re-check consent at generation time (it may have been revoked/expired since upload)."""
    now = datetime.now(UTC)
    for r in m.references:
        if r.real_person and r.approved:
            c = db.get(ConsentRecord, r.consent_id) if r.consent_id else None
            if c is None or c.revoked or not c.verified or (c.expires_at and c.expires_at.replace(tzinfo=UTC) < now):
                raise HTTPException(409, "A real-person reference on this model no longer has valid consent; "
                                         "remove it or renew consent")
