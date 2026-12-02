"""Model -> JSON serialisers (signed URLs added here)."""
from app.models import (
    Campaign,
    ConsentRecord,
    ContentCalendarEntry,
    GeneratedImage,
    GenerationJob,
    Influencer,
    ModelCategory,
    ModelIdentityReference,
    ModelProfile,
    ModelVersion,
    Photoshoot,
    Product,
    Project,
    User,
)
from app.services.files import signed_url


def _base(o) -> dict:
    return {"id": str(o.id), "created_at": o.created_at.isoformat(), "updated_at": o.updated_at.isoformat()}


def user(u: User, private: bool = True) -> dict:
    d = _base(u) | {"email": u.email, "full_name": u.full_name, "is_active": u.is_active, "is_suspended": u.is_suspended,
                    "suspension_reason": u.suspension_reason, "roles": u.role_names,
                    "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None}
    if private:
        d["permissions"] = sorted(u.permission_codes)
        if u.settings:
            d["settings"] = {"theme": u.settings.theme, "default_candidates": u.settings.default_candidates,
                             "default_resolution": u.settings.default_resolution,
                             "advanced_mode": u.settings.advanced_mode, "preferences": u.settings.preferences}
    return d


def image(i: GeneratedImage) -> dict:
    return _base(i) | {
        "job_id": str(i.job_id) if i.job_id else None, "model_id": str(i.model_id) if i.model_id else None,
        "project_id": str(i.project_id) if i.project_id else None,
        "parent_image_id": str(i.parent_image_id) if i.parent_image_id else None,
        "url": signed_url(i.storage_key), "thumbnail_url": signed_url(i.thumbnail_key or i.storage_key),
        "storage_key": i.storage_key,
        "width": i.width, "height": i.height, "size_bytes": i.size_bytes, "seed": i.seed, "kind": i.kind,
        "is_favorite": i.is_favorite, "review_status": i.review_status, "ai_generated": i.ai_generated, "quality": i.quality, "tags": i.tags, "meta": i.meta,
    }


def job(j: GenerationJob, images: list[GeneratedImage] | None = None) -> dict:
    p = j.parameters
    d = _base(j) | {
        "job_type": j.job_type.value, "status": j.status.value, "priority": j.priority, "progress": j.progress,
        "message": j.message, "error": j.error, "worker_id": j.worker_id, "attempts": j.attempts,
        "owner_id": str(j.owner_id),
        "project_id": str(j.project_id) if j.project_id else None, "model_id": str(j.model_id) if j.model_id else None,
        "photoshoot_id": str(j.photoshoot_id) if j.photoshoot_id else None,
        "started_at": j.started_at.isoformat() if j.started_at else None,
        "finished_at": j.finished_at.isoformat() if j.finished_at else None, "result": j.result,
        "parameters": None if p is None else {
            "prompt": p.prompt, "negative_prompt": p.negative_prompt, "user_prompt": p.user_prompt, "width": p.width,
            "height": p.height, "steps": p.steps, "guidance_scale": p.guidance_scale, "seed": p.seed,
            "num_images": p.num_images, "strength": p.strength, "attributes": p.attributes, "extra": p.extra,
        },
    }
    if images is not None:
        d["images"] = [image(i) for i in images]
    return d


def reference(r: ModelIdentityReference) -> dict:
    return _base(r) | {"url": signed_url(r.storage_key), "storage_key": r.storage_key, "view": r.view,
                       "expression": r.expression, "is_primary": r.is_primary, "approved": r.approved,
                       "source": r.source, "real_person": r.real_person,
                       "consent_id": str(r.consent_id) if r.consent_id else None}


def version(v: ModelVersion) -> dict:
    return _base(v) | {"version": v.version, "snapshot": v.snapshot, "note": v.note}


def model_profile(m: ModelProfile, detail: bool = False, cover_key: str | None = None) -> dict:
    d = _base(m) | {
        "model_code": m.model_code, "name": m.name, "gender": m.gender.value, "status": m.status.value,
        "category_id": str(m.category_id) if m.category_id else None,
        "project_id": str(m.project_id) if m.project_id else None, "attributes": m.attributes,
        "base_prompt": m.base_prompt, "negative_prompt": m.negative_prompt, "seed": m.seed,
        "identity_strength": m.identity_strength, "has_lora": bool(m.lora_path), "lora_trigger": m.lora_trigger,
        "lora_scale": m.lora_scale, "current_version": m.current_version, "tags": m.tags,
        "is_favorite": m.is_favorite, "identity_report": m.identity_report or {}, "auto_train": m.auto_train,
        "reference_candidates": sum(1 for r in m.references if not r.approved and r.source == "auto_candidate"),
        "brand_id": str(m.brand_id) if m.brand_id else None,
        "duplicated_from_id": str(m.duplicated_from_id) if m.duplicated_from_id else None,
        "cover_url": signed_url(cover_key) if cover_key else None,
    }
    if cover_key is None:
        primary = next((r for r in m.references if r.is_primary), m.references[0] if m.references else None)
        d["cover_url"] = signed_url(primary.storage_key) if primary else None
    if detail:
        d["references"] = [reference(r) for r in m.references]
        d["versions"] = [version(v) for v in m.versions]
    return d


def category(c: ModelCategory) -> dict:
    return _base(c) | {"slug": c.slug, "name": c.name, "description": c.description, "is_builtin": c.is_builtin,
                       "prompt_template": c.prompt_template, "negative_prompt": c.negative_prompt,
                       "default_attributes": c.default_attributes}


def consent(c: ConsentRecord) -> dict:
    return _base(c) | {"subject_name": c.subject_name, "subject_is_adult": c.subject_is_adult, "scope": c.scope,
                       "has_document": bool(c.document_key), "verified": c.verified, "revoked": c.revoked,
                       "expires_at": c.expires_at.isoformat() if c.expires_at else None, "owner_id": str(c.owner_id)}


def project(p: Project, counts: dict | None = None) -> dict:
    return _base(p) | {"name": p.name, "description": p.description, "archived": p.archived,
                       "saved_settings": p.saved_settings, "tags": p.tags, "revision": p.revision,
                       "revision_log": p.revision_log[-20:], **(counts or {})}


def product(p: Product) -> dict:
    return _base(p) | {"name": p.name, "sku": p.sku, "category": p.category, "image_url": signed_url(p.image_key),
                       "cutout_url": signed_url(p.cutout_key), "image_key": p.image_key, "cutout_key": p.cutout_key,
                       "extra_views": {k: signed_url(v) for k, v in p.extra_view_keys.items()},
                       "color_profile": p.color_profile, "description": p.description, "tags": p.tags,
                       "project_id": str(p.project_id) if p.project_id else None}


def photoshoot(s: Photoshoot) -> dict:
    return _base(s) | {"name": s.name, "scene": s.scene, "settings": s.settings, "status": s.status,
                       "model_id": str(s.model_id) if s.model_id else None,
                       "project_id": str(s.project_id) if s.project_id else None,
                       "campaign_id": str(s.campaign_id) if s.campaign_id else None}


def influencer(i: Influencer) -> dict:
    return _base(i) | {"name": i.name, "handle": i.handle, "bio": i.bio, "personality": i.personality,
                       "brand_positioning": i.brand_positioning, "visual_style": i.visual_style,
                       "content_themes": i.content_themes, "hashtags": i.hashtags, "disclosure_text": i.disclosure_text,
                       "model_id": str(i.model_id) if i.model_id else None}


def campaign(c: Campaign) -> dict:
    return _base(c) | {"name": c.name, "brand": c.brand, "objective": c.objective, "status": c.status,
                       "influencer_id": str(c.influencer_id) if c.influencer_id else None,
                       "project_id": str(c.project_id) if c.project_id else None,
                       "start_date": c.start_date.isoformat() if c.start_date else None,
                       "end_date": c.end_date.isoformat() if c.end_date else None,
                       "image_ids": c.image_ids, "notes": c.notes}


def calendar_entry(e: ContentCalendarEntry) -> dict:
    return _base(e) | {"influencer_id": str(e.influencer_id), "campaign_id": str(e.campaign_id) if e.campaign_id else None,
                       "scheduled_for": e.scheduled_for.isoformat(), "platform": e.platform, "title": e.title,
                       "caption": e.caption, "hashtags": e.hashtags, "image_ids": e.image_ids, "status": e.status}
