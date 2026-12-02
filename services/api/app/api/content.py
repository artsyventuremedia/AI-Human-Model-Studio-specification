"""Influencer studio, brand ambassador studio, campaigns, content calendar and captions."""
import random
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import serializers as S
from app.core.db import get_db
from app.core.deps import get_owned, require
from app.models import (
    Brand,
    Campaign,
    ContentCalendarEntry,
    GeneratedImage,
    GenerationJob,
    Influencer,
    JobType,
    ModelProfile,
    Photoshoot,
    User,
)
from app.schemas import CalendarEntryIn, CampaignIn, CaptionIn, InfluencerIn
from app.services import captions, jobs, presets

router = APIRouter(tags=["influencers & campaigns"])
inf = require("influencer:use")


class InfluencerCreate(InfluencerIn):
    kind: str = "influencer"
    brand_id: uuid.UUID | None = None


class InfluencerPatch(InfluencerCreate):
    name: str | None = None  # type: ignore[assignment]


class CampaignCreate(CampaignIn):
    brand_id: uuid.UUID | None = None


def _check_refs(db: Session, user: User, model_id=None, brand_id=None, influencer_id=None, campaign_id=None,
                image_ids=()):
    if model_id:
        get_owned(db, ModelProfile, model_id, user)
    if brand_id:
        get_owned(db, Brand, brand_id, user)
    if influencer_id:
        get_owned(db, Influencer, influencer_id, user)
    if campaign_id:
        get_owned(db, Campaign, campaign_id, user)
    for i in image_ids:
        get_owned(db, GeneratedImage, i, user)


# ---------------------------------------------------------------- influencers & ambassadors
@router.get("/influencers")
def list_influencers(kind: str | None = Query(None, pattern="^(influencer|ambassador)$"), brand_id: uuid.UUID | None = None,
                     user: User = Depends(inf), db: Session = Depends(get_db)):
    stmt = select(Influencer).where(Influencer.org_id == user.org_id)
    if kind:
        stmt = stmt.where(Influencer.kind == kind)
    if brand_id:
        stmt = stmt.where(Influencer.brand_id == brand_id)
    out = []
    for i in db.scalars(stmt.order_by(Influencer.updated_at.desc())).all():
        m = db.get(ModelProfile, i.model_id) if i.model_id else None
        out.append(S.influencer(i) | {"kind": i.kind, "brand_id": str(i.brand_id) if i.brand_id else None,
                                      "model": S.model_profile(m) if m else None})
    return out


@router.post("/influencers", status_code=201)
def create_influencer(body: InfluencerCreate, user: User = Depends(inf), db: Session = Depends(get_db)):
    if body.kind not in ("influencer", "ambassador"):
        raise HTTPException(422, "kind must be influencer or ambassador")
    if body.kind == "ambassador" and not body.brand_id:
        raise HTTPException(422, "Brand ambassadors must belong to a brand")
    _check_refs(db, user, model_id=body.model_id, brand_id=body.brand_id)
    i = Influencer(owner_id=user.id, org_id=user.org_id, **body.model_dump())
    db.add(i)
    if body.model_id and body.brand_id:
        db.get(ModelProfile, body.model_id).brand_id = body.brand_id
    db.commit()
    return S.influencer(i) | {"kind": i.kind, "brand_id": str(i.brand_id) if i.brand_id else None}


@router.get("/influencers/{influencer_id}")
def get_influencer(influencer_id: uuid.UUID, user: User = Depends(inf), db: Session = Depends(get_db)):
    i = get_owned(db, Influencer, influencer_id, user)
    m = db.get(ModelProfile, i.model_id) if i.model_id else None
    images = []
    if i.model_id:
        images = db.scalars(select(GeneratedImage).where(GeneratedImage.model_id == i.model_id,
                                                         GeneratedImage.is_deleted.is_(False))
                            .order_by(GeneratedImage.created_at.desc()).limit(60)).all()
    camps = db.scalars(select(Campaign).where(Campaign.influencer_id == i.id).order_by(Campaign.created_at.desc())).all()
    cal = db.scalars(select(ContentCalendarEntry).where(ContentCalendarEntry.influencer_id == i.id)
                     .order_by(ContentCalendarEntry.scheduled_for)).all()
    return S.influencer(i) | {"kind": i.kind, "brand_id": str(i.brand_id) if i.brand_id else None,
                              "model": S.model_profile(m, detail=True) if m else None,
                              "images": [S.image(x) for x in images], "campaigns": [S.campaign(c) for c in camps],
                              "calendar": [S.calendar_entry(e) for e in cal]}


@router.patch("/influencers/{influencer_id}")
def update_influencer(influencer_id: uuid.UUID, body: InfluencerPatch, user: User = Depends(inf),
                      db: Session = Depends(get_db)):
    i = get_owned(db, Influencer, influencer_id, user)
    data = body.model_dump(exclude_unset=True)
    _check_refs(db, user, model_id=data.get("model_id"), brand_id=data.get("brand_id"))
    for k, v in data.items():
        setattr(i, k, v)
    db.commit()
    return S.influencer(i) | {"kind": i.kind, "brand_id": str(i.brand_id) if i.brand_id else None}


@router.delete("/influencers/{influencer_id}", status_code=204)
def delete_influencer(influencer_id: uuid.UUID, user: User = Depends(inf), db: Session = Depends(get_db)):
    db.delete(get_owned(db, Influencer, influencer_id, user))
    db.commit()


@router.post("/influencers/{influencer_id}/captions")
def make_captions(influencer_id: uuid.UUID, body: CaptionIn, user: User = Depends(inf), db: Session = Depends(get_db)):
    i = get_owned(db, Influencer, influencer_id, user)
    brand = db.get(Brand, i.brand_id).name if i.brand_id else None
    data = S.influencer(i)
    return captions.generate_captions(data, body.topic, platform=body.platform, count=body.count,
                                      call_to_action=body.call_to_action, brand=brand)


@router.get("/influencers/{influencer_id}/ideas")
def ideas(influencer_id: uuid.UUID, n: int = Query(8, ge=1, le=30), user: User = Depends(inf),
          db: Session = Depends(get_db)):
    return captions.content_ideas(S.influencer(get_owned(db, Influencer, influencer_id, user)), n)


@router.post("/influencers/{influencer_id}/content", status_code=202)
def generate_content(influencer_id: uuid.UUID, body: dict, user: User = Depends(require("influencer:use", "studio:use")),
                     db: Session = Depends(get_db)):
    """Generate on-brand images for an influencer/ambassador using their saved identity and visual style."""
    from app.services import identity

    i = get_owned(db, Influencer, influencer_id, user)
    if not i.model_id:
        raise HTTPException(409, "Attach a saved model identity to this persona first")
    m = get_owned(db, ModelProfile, i.model_id, user)
    identity.assert_model_usable(db, m)
    scene = body.get("scene") or (i.visual_style or {}).get("scene")
    if scene and scene not in presets.SCENES:
        raise HTTPException(422, "Unknown scene")
    style = i.visual_style or {}
    overrides = {k: style[k] for k in ("lighting", "photography_style", "makeup", "clothing") if style.get(k)}
    brand_rules = ""
    if i.brand_id:
        g = (db.get(Brand, i.brand_id).guidelines or {})
        brand_rules = ", ".join(x for x in [g.get("styling"), ", ".join(g.get("palette", [])) and
                                            f"brand colour palette {', '.join(g.get('palette', []))}"] if x)
    prompt, negative, attrs = identity.model_prompt(db, m, overrides=overrides,
                                                    user_prompt=", ".join(x for x in [str(body.get("prompt", ""))[:500],
                                                                                      brand_rules] if x), scene=scene)
    n = max(1, min(int(body.get("num_images", 4)), 8))
    job = jobs.enqueue(db, user, JobType.identity, prompt=prompt, negative_prompt=negative, attributes=attrs,
                       user_prompt=str(body.get("prompt", ""))[:500], inputs={"identity": identity.conditioning(m)},
                       width=1024 if body.get("format") == "landscape" else 864, height=864 if body.get("format") == "landscape" else 1080,
                       seed=random.randint(0, 2**32 - 1), num_images=n, model_id=m.id,
                       extra={"purpose": "influencer_content", "influencer_id": str(i.id), "scene": scene})
    return S.job(job)


# ---------------------------------------------------------------- campaigns
def _campaign(db: Session, c: Campaign, detail: bool = False) -> dict:
    d = S.campaign(c) | {"brand_id": str(c.brand_id) if c.brand_id else None}
    if detail:
        imgs = [db.get(GeneratedImage, uuid.UUID(x)) for x in c.image_ids]
        shoots = db.scalars(select(Photoshoot).where(Photoshoot.campaign_id == c.id)).all()
        d |= {"images": [S.image(i) for i in imgs if i and not i.is_deleted],
              "photoshoots": [S.photoshoot(s) for s in shoots]}
    return d


@router.get("/campaigns")
def list_campaigns(status: str | None = None, brand_id: uuid.UUID | None = None, influencer_id: uuid.UUID | None = None,
                   user: User = Depends(inf), db: Session = Depends(get_db)):
    stmt = select(Campaign).where(Campaign.org_id == user.org_id)
    if status:
        stmt = stmt.where(Campaign.status == status)
    if brand_id:
        stmt = stmt.where(Campaign.brand_id == brand_id)
    if influencer_id:
        stmt = stmt.where(Campaign.influencer_id == influencer_id)
    return [_campaign(db, c) for c in db.scalars(stmt.order_by(Campaign.created_at.desc())).all()]


@router.post("/campaigns", status_code=201)
def create_campaign(body: CampaignCreate, user: User = Depends(inf), db: Session = Depends(get_db)):
    _check_refs(db, user, brand_id=body.brand_id, influencer_id=body.influencer_id, image_ids=body.image_ids)
    if body.start_date and body.end_date and body.end_date < body.start_date:
        raise HTTPException(422, "end_date must be after start_date")
    data = body.model_dump()
    data["image_ids"] = [str(x) for x in body.image_ids]
    c = Campaign(owner_id=user.id, org_id=user.org_id, **data)
    if c.brand_id and not c.brand:
        c.brand = db.get(Brand, c.brand_id).name
    db.add(c)
    db.commit()
    return _campaign(db, c)


@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: uuid.UUID, user: User = Depends(inf), db: Session = Depends(get_db)):
    return _campaign(db, get_owned(db, Campaign, campaign_id, user), detail=True)


@router.patch("/campaigns/{campaign_id}")
def update_campaign(campaign_id: uuid.UUID, body: dict, user: User = Depends(inf), db: Session = Depends(get_db)):
    c = get_owned(db, Campaign, campaign_id, user)
    merged = CampaignCreate(**{**_campaign(db, c), **body})
    _check_refs(db, user, brand_id=merged.brand_id, influencer_id=merged.influencer_id, image_ids=merged.image_ids)
    for k, v in merged.model_dump().items():
        if k in body:
            setattr(c, k, [str(x) for x in v] if k == "image_ids" else v)
    db.commit()
    return _campaign(db, c)


@router.post("/campaigns/{campaign_id}/images")
def add_campaign_images(campaign_id: uuid.UUID, body: dict, user: User = Depends(inf), db: Session = Depends(get_db)):
    c = get_owned(db, Campaign, campaign_id, user)
    ids = [uuid.UUID(str(x)) for x in body.get("image_ids", [])]
    _check_refs(db, user, image_ids=ids)
    c.image_ids = list(dict.fromkeys([*c.image_ids, *[str(x) for x in ids]]))
    db.commit()
    return _campaign(db, c)


@router.delete("/campaigns/{campaign_id}", status_code=204)
def delete_campaign(campaign_id: uuid.UUID, user: User = Depends(inf), db: Session = Depends(get_db)):
    db.delete(get_owned(db, Campaign, campaign_id, user))
    db.commit()


# ---------------------------------------------------------------- content calendar
@router.get("/calendar")
def list_calendar(influencer_id: uuid.UUID | None = None, start: datetime | None = None, end: datetime | None = None,
                  user: User = Depends(inf), db: Session = Depends(get_db)):
    stmt = select(ContentCalendarEntry).where(ContentCalendarEntry.org_id == user.org_id)
    if influencer_id:
        stmt = stmt.where(ContentCalendarEntry.influencer_id == influencer_id)
    if start:
        stmt = stmt.where(ContentCalendarEntry.scheduled_for >= start)
    if end:
        stmt = stmt.where(ContentCalendarEntry.scheduled_for <= end)
    return [S.calendar_entry(e) for e in db.scalars(stmt.order_by(ContentCalendarEntry.scheduled_for)).all()]


@router.post("/calendar", status_code=201)
def create_entry(body: CalendarEntryIn, user: User = Depends(inf), db: Session = Depends(get_db)):
    _check_refs(db, user, influencer_id=body.influencer_id, campaign_id=body.campaign_id, image_ids=body.image_ids)
    data = body.model_dump()
    data["image_ids"] = [str(x) for x in body.image_ids]
    e = ContentCalendarEntry(owner_id=user.id, org_id=user.org_id, **data)
    db.add(e)
    db.commit()
    return S.calendar_entry(e)


@router.patch("/calendar/{entry_id}")
def update_entry(entry_id: uuid.UUID, body: dict, user: User = Depends(inf), db: Session = Depends(get_db)):
    e = get_owned(db, ContentCalendarEntry, entry_id, user)
    merged = CalendarEntryIn(**{**S.calendar_entry(e), **body})
    _check_refs(db, user, influencer_id=merged.influencer_id, campaign_id=merged.campaign_id, image_ids=merged.image_ids)
    for k, v in merged.model_dump().items():
        if k in body:
            setattr(e, k, [str(x) for x in v] if k == "image_ids" else v)
    db.commit()
    return S.calendar_entry(e)


@router.delete("/calendar/{entry_id}", status_code=204)
def delete_entry(entry_id: uuid.UUID, user: User = Depends(inf), db: Session = Depends(get_db)):
    db.delete(get_owned(db, ContentCalendarEntry, entry_id, user))
    db.commit()
