"""Photoshoot studio + clothing & product studio."""
import io
import random
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import serializers as S
from app.core.db import get_db
from app.core.deps import get_owned, require
from app.core.storage import get_storage
from app.models import (
    GeneratedImage,
    GenerationJob,
    JobType,
    ModelProfile,
    ModelStatus,
    Outfit,
    Photoshoot,
    Product,
    User,
)
from app.schemas import ColorVariationIn, OutfitIn, PhotoshootIn, ProductUpdateIn, TryOnIn
from app.services import identity, jobs, presets
from app.services.uploads import save_image_upload

router = APIRouter(tags=["studio"])
studio = require("studio:use")

GARMENT_CATEGORIES = ["top", "bottom", "dress", "outerwear", "ethnic", "saree", "kurta", "suit", "jewellery",
                      "accessory", "footwear", "bag", "eyewear"]
VIEW_PHRASES = {"front": "front view, facing camera", "back": "back view, model facing away from camera",
                "side": "side view, full profile"}


# ---------------------------------------------------------------- photoshoots
def _photoshoot_jobs(db: Session, user: User, shoot: Photoshoot, m: ModelProfile, body: PhotoshootIn,
                     outfit_text: str | None) -> list[GenerationJob]:
    identity.assert_model_usable(db, m)
    cond = identity.conditioning(m)
    created = []
    for pose in body.poses:
        overrides = {"pose": pose, "camera_angle": body.camera_angle, "framing": body.framing, "lens": body.lens,
                     "lighting": body.lighting, "depth_of_field": body.depth_of_field, "composition": body.composition}
        if outfit_text:
            overrides["clothing"] = outfit_text
        prompt, negative, attrs = identity.model_prompt(db, m, overrides=overrides, user_prompt=body.extra_prompt,
                                                        scene=body.scene)
        st = body.settings
        created.append(jobs.enqueue(
            db, user, JobType.photoshoot, prompt=prompt, negative_prompt=negative, user_prompt=body.extra_prompt,
            attributes=attrs, inputs={"identity": cond, "pose_preset": pose}, width=st.width, height=st.height,
            steps=st.steps, guidance_scale=st.guidance_scale, seed=random.randint(0, 2**32 - 1),
            num_images=body.images_per_pose, model_id=m.id, project_id=shoot.project_id, photoshoot_id=shoot.id,
            extra={"purpose": "photoshoot", "scene": body.scene, "pose": pose}, commit=False))
    return created


@router.post("/photoshoots", status_code=202)
def create_photoshoot(body: PhotoshootIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    if body.scene not in presets.SCENES:
        raise HTTPException(422, f"Unknown scene; choose one of {sorted(presets.SCENES)}")
    unknown = [p for p in body.poses if p not in presets.POSES]
    if unknown:
        raise HTTPException(422, f"Unknown poses: {unknown}")
    m = get_owned(db, ModelProfile, body.model_id, user)
    if m.status == ModelStatus.archived:
        raise HTTPException(409, "Model is archived")
    outfit_text = body.outfit_text
    if body.outfit_id:
        outfit = get_owned(db, Outfit, body.outfit_id, user)
        outfit_text = outfit.description or outfit.name
    shoot = Photoshoot(owner_id=user.id, org_id=user.org_id, project_id=body.project_id, model_id=m.id, outfit_id=body.outfit_id,
                       campaign_id=body.campaign_id, name=body.name, scene=body.scene, status="generating",
                       settings=body.model_dump(mode="json", exclude={"name", "model_id", "project_id", "outfit_id",
                                                                      "campaign_id"}))
    db.add(shoot)
    db.flush()
    created = _photoshoot_jobs(db, user, shoot, m, body, outfit_text)
    db.commit()
    for j in created:
        jobs.notify_workers(j)
    return S.photoshoot(shoot) | {"jobs": [S.job(j) for j in created]}


@router.get("/photoshoots")
def list_photoshoots(model_id: uuid.UUID | None = None, project_id: uuid.UUID | None = None,
                     user: User = Depends(studio), db: Session = Depends(get_db)):
    stmt = select(Photoshoot).where(Photoshoot.org_id == user.org_id)
    if model_id:
        stmt = stmt.where(Photoshoot.model_id == model_id)
    if project_id:
        stmt = stmt.where(Photoshoot.project_id == project_id)
    return [S.photoshoot(s) for s in db.scalars(stmt.order_by(Photoshoot.created_at.desc())).all()]


@router.get("/photoshoots/{shoot_id}")
def get_photoshoot(shoot_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    s = get_owned(db, Photoshoot, shoot_id, user)
    js = db.scalars(select(GenerationJob).where(GenerationJob.photoshoot_id == s.id).order_by(GenerationJob.created_at)).all()
    job_ids = [j.id for j in js]
    imgs = db.scalars(select(GeneratedImage).where(GeneratedImage.job_id.in_(job_ids), GeneratedImage.is_deleted.is_(False))
                      .order_by(GeneratedImage.created_at)).all() if job_ids else []
    return S.photoshoot(s) | {"jobs": [S.job(j) for j in js], "images": [S.image(i) for i in imgs]}


@router.post("/photoshoots/{shoot_id}/rerun", status_code=202)
def rerun_photoshoot(shoot_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    s = get_owned(db, Photoshoot, shoot_id, user)
    m = get_owned(db, ModelProfile, s.model_id, user) if s.model_id else None
    if m is None:
        raise HTTPException(409, "Photoshoot model no longer exists")
    body = PhotoshootIn(name=s.name, model_id=m.id, scene=s.scene, **{k: v for k, v in s.settings.items()
                                                                      if k in PhotoshootIn.model_fields})
    created = _photoshoot_jobs(db, user, s, m, body, body.outfit_text)
    s.status = "generating"
    db.commit()
    for j in created:
        jobs.notify_workers(j)
    return S.photoshoot(s) | {"jobs": [S.job(j) for j in created]}


@router.delete("/photoshoots/{shoot_id}", status_code=204)
def delete_photoshoot(shoot_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    db.delete(get_owned(db, Photoshoot, shoot_id, user))
    db.commit()


# ---------------------------------------------------------------- products
def color_profile(png_bytes: bytes) -> dict:
    """Dominant colours of the (non-transparent) garment pixels, used for garment-fidelity QC."""
    img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    img.thumbnail((256, 256))
    pixels = [p[:3] for p in img.getdata() if p[3] > 128]
    if not pixels:
        pixels = [p[:3] for p in img.getdata()]
    small = Image.new("RGB", (len(pixels), 1))
    small.putdata(pixels)
    pal = small.quantize(colors=5, method=Image.Quantize.MEDIANCUT)
    counts = sorted(pal.getcolors() or [], reverse=True)
    palette = pal.getpalette() or []
    total = sum(c for c, _ in counts) or 1
    return {"dominant": [{"rgb": palette[i * 3:i * 3 + 3], "share": round(c / total, 3)} for c, i in counts]}


@router.post("/products", status_code=201)
def upload_product(name: str = Form(...), category: str = Form("top"), sku: str | None = Form(None),
                   description: str = Form(""), project_id: uuid.UUID | None = Form(None),
                   file: UploadFile = File(...), back_view: UploadFile | None = File(None),
                   side_view: UploadFile | None = File(None), auto_cutout: bool = Form(True),
                   user: User = Depends(studio), db: Session = Depends(get_db)):
    if category not in GARMENT_CATEGORIES:
        raise HTTPException(422, f"category must be one of {GARMENT_CATEGORIES}")
    key, _, _ = save_image_upload(db, user.id, file, "product")
    extra = {}
    for label, f in (("back", back_view), ("side", side_view)):
        if f is not None and f.filename:
            extra[label], _, _ = save_image_upload(db, user.id, f, "product")
    p = Product(owner_id=user.id, org_id=user.org_id, project_id=project_id, name=name, sku=sku, category=category, image_key=key,
                extra_view_keys=extra, description=description, color_profile=color_profile(get_storage().get(key)))
    db.add(p)
    db.flush()
    job = None
    if auto_cutout:
        job = jobs.enqueue(db, user, JobType.product_cutout, inputs={"source_key": key}, num_images=1,
                           extra={"product_id": str(p.id), "purpose": "product_cutout"}, project_id=project_id, commit=False)
    db.commit()
    if job:
        jobs.notify_workers(job)
    return S.product(p) | {"cutout_job_id": str(job.id) if job else None}


@router.get("/products")
def list_products(category: str | None = None, q: str | None = Query(None, max_length=100),
                  project_id: uuid.UUID | None = None, user: User = Depends(studio), db: Session = Depends(get_db)):
    stmt = select(Product).where(Product.org_id == user.org_id)
    if category:
        stmt = stmt.where(Product.category == category)
    if project_id:
        stmt = stmt.where(Product.project_id == project_id)
    if q:
        stmt = stmt.where(Product.name.ilike(f"%{q}%") | Product.sku.ilike(f"%{q}%"))
    return [S.product(p) for p in db.scalars(stmt.order_by(Product.created_at.desc())).all()]


@router.get("/products/{product_id}")
def get_product(product_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Product, product_id, user)
    imgs = db.scalars(select(GeneratedImage).where(GeneratedImage.org_id == user.org_id, GeneratedImage.is_deleted.is_(False))
                      .order_by(GeneratedImage.created_at.desc()).limit(500)).all()
    visuals = [i for i in imgs if (i.meta or {}).get("product_id") == str(p.id)]
    return S.product(p) | {"visuals": [S.image(i) for i in visuals]}


@router.patch("/products/{product_id}")
def update_product(product_id: uuid.UUID, body: ProductUpdateIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Product, product_id, user)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    db.commit()
    return S.product(p)


@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    db.delete(get_owned(db, Product, product_id, user))
    db.commit()


@router.post("/products/{product_id}/cutout", status_code=202)
def product_cutout(product_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Product, product_id, user)
    job = jobs.enqueue(db, user, JobType.product_cutout, inputs={"source_key": p.image_key}, num_images=1,
                       extra={"product_id": str(p.id), "purpose": "product_cutout"}, project_id=p.project_id)
    return S.job(job)


@router.post("/garments/tryon", status_code=202)
def batch_tryon(body: TryOnIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    """Batch product visualisation: every product x model x view combination becomes one job."""
    products = [get_owned(db, Product, pid, user) for pid in body.product_ids]
    models = [get_owned(db, ModelProfile, mid, user) for mid in body.model_ids]
    if len(products) * len(models) * len(body.views) > 200:
        raise HTTPException(422, "Batch too large (max 200 combinations)")
    created = []
    for m in models:
        identity.assert_model_usable(db, m)
        cond = identity.conditioning(m)
        for p in products:
            for view in body.views:
                garment_key = p.extra_view_keys.get(view) or p.cutout_key or p.image_key
                garment_desc = f"wearing the {p.name}" + (f", {p.description}" if p.description else "")
                prompt, negative, attrs = identity.model_prompt(
                    db, m, overrides={"clothing": garment_desc, "framing": "full_body" if p.category not in
                                      ("jewellery", "eyewear") else "head_shoulders",
                                      "photography_style": "catalogue", "lighting": "high_key",
                                      "background": body.background},
                    user_prompt=f"{VIEW_PHRASES[view]}, {body.extra_prompt}".strip(", "), scene=body.scene,
                    extra_negative="distorted garment, wrong colour, missing pattern, altered logo")
                created.append(jobs.enqueue(
                    db, user, JobType.tryon, prompt=prompt, negative_prompt=negative, attributes=attrs,
                    inputs={"identity": cond, "garment_key": garment_key, "garment_category": p.category,
                            "garment_color_profile": p.color_profile},
                    width=832, height=1216, seed=random.randint(0, 2**32 - 1), num_images=body.images_per_view,
                    model_id=m.id, project_id=body.project_id or p.project_id,
                    extra={"purpose": "tryon", "product_id": str(p.id), "view": view,
                           "preserve_strength": body.preserve_strength}, commit=False))
    db.commit()
    for j in created:
        jobs.notify_workers(j)
    return {"jobs": [S.job(j) for j in created], "count": len(created)}


@router.post("/garments/tryon/replace-outfit", status_code=202)
def replace_outfit(image_id: uuid.UUID = Form(...), product_id: uuid.UUID = Form(...), user: User = Depends(studio),
                   db: Session = Depends(get_db)):
    """Outfit replacement on an existing image: segment clothing, inpaint with garment conditioning."""
    img = get_owned(db, GeneratedImage, image_id, user)
    p = get_owned(db, Product, product_id, user)
    job = jobs.enqueue(db, user, JobType.tryon, prompt=f"person wearing the {p.name}, {p.description}",
                       inputs={"source_key": img.storage_key, "garment_key": p.cutout_key or p.image_key,
                               "garment_category": p.category, "garment_color_profile": p.color_profile},
                       width=img.width, height=img.height, num_images=1, model_id=img.model_id, project_id=img.project_id,
                       extra={"purpose": "outfit_replacement", "product_id": str(p.id), "parent_image_id": str(img.id)})
    return S.job(job)


@router.post("/garments/color-variations", status_code=202)
def color_variations(body: ColorVariationIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    img = get_owned(db, GeneratedImage, body.image_id, user)
    job = jobs.enqueue(db, user, JobType.color_variation, prompt=body.garment_prompt,
                       inputs={"source_key": img.storage_key}, width=img.width, height=img.height,
                       num_images=len(body.colors), model_id=img.model_id, project_id=img.project_id,
                       extra={"colors": body.colors, "parent_image_id": str(img.id), "purpose": "color_variation",
                              "product_id": (img.meta or {}).get("product_id")})
    return S.job(job)


# ---------------------------------------------------------------- outfits
@router.get("/garments/outfits")
def list_outfits(user: User = Depends(studio), db: Session = Depends(get_db)):
    rows = db.scalars(select(Outfit).where(Outfit.org_id == user.org_id).order_by(Outfit.created_at.desc())).all()
    return [{"id": str(o.id), "name": o.name, "description": o.description, "product_ids": o.product_ids,
             "style_tags": o.style_tags, "created_at": o.created_at.isoformat()} for o in rows]


@router.post("/garments/outfits", status_code=201)
def create_outfit(body: OutfitIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    for pid in body.product_ids:
        get_owned(db, Product, pid, user)
    o = Outfit(owner_id=user.id, org_id=user.org_id, name=body.name, description=body.description,
               product_ids=[str(p) for p in body.product_ids], style_tags=body.style_tags)
    db.add(o)
    db.commit()
    return {"id": str(o.id), "name": o.name, "description": o.description, "product_ids": o.product_ids,
            "style_tags": o.style_tags}


@router.delete("/garments/outfits/{outfit_id}", status_code=204)
def delete_outfit(outfit_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    db.delete(get_owned(db, Outfit, outfit_id, user))
    db.commit()
