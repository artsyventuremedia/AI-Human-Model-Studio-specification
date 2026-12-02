"""Image library, editing, uploads, signed file serving, export, projects & folders."""
import io
import json
import random
import uuid
import zipfile
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from PIL import Image, PngImagePlugin
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import serializers as S
from app.core.db import get_db
from app.core.deps import get_owned, require
from app.core.storage import get_storage
from app.models import (
    GeneratedImage,
    GenerationJob,
    ImageEdit,
    JobType,
    ModelProfile,
    Project,
    ProjectAsset,
    ProjectFolder,
    User,
)
from app.schemas import (
    AssetIn,
    AssetUpdateIn,
    EditIn,
    ExportIn,
    FolderIn,
    ImageUpdateIn,
    ProjectIn,
    ProjectUpdateIn,
)
from app.services import files, jobs
from app.services.audit import audit
from app.services.uploads import save_image_upload, save_mask_upload

router = APIRouter(tags=["assets"])
studio = require("studio:use")

EDIT_JOB_TYPES = {
    "inpaint": JobType.inpaint, "outpaint": JobType.outpaint, "remove_background": JobType.remove_background,
    "replace_background": JobType.replace_background, "remove_object": JobType.remove_object,
    "face_refine": JobType.face_refine, "restore": JobType.restore, "upscale": JobType.upscale,
    "relight": JobType.relight, "variation": JobType.variation, "img2img": JobType.img2img,
}
MASK_REQUIRED = {"inpaint", "remove_object"}


def _own_key(user: User, key: str) -> None:
    if f"/{user.id}/" not in key:
        raise HTTPException(403, "Storage key does not belong to you")


# ---------------------------------------------------------------- files
@router.get("/assets/files/{key:path}", include_in_schema=False)
def serve_file(key: str, exp: int = Query(...), sig: str = Query(...)):
    if not files.verify(key, exp, sig):
        raise HTTPException(403, "Invalid or expired link")
    try:
        data = get_storage().get(key)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(404, "File not found") from e
    ext = key.rsplit(".", 1)[-1].lower()
    media = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp",
             "gif": "image/gif", "pdf": "application/pdf",
             "safetensors": "application/octet-stream"}.get(ext, "application/octet-stream")
    return Response(data, media_type=media, headers={"Cache-Control": "private, max-age=3600",
                                                     "X-Content-Type-Options": "nosniff"})


@router.post("/assets/uploads/image", status_code=201)
def upload_image(file: UploadFile = File(...), purpose: str = Form("edit"), user: User = Depends(studio),
                 db: Session = Depends(get_db)):
    if purpose not in ("edit", "source", "pose", "background"):
        raise HTTPException(422, "Invalid purpose")
    key, w, h = save_image_upload(db, user.id, file, f"upload-{purpose}")
    db.commit()
    return {"key": key, "url": files.signed_url(key), "width": w, "height": h}


@router.post("/assets/uploads/mask", status_code=201)
def upload_mask(file: UploadFile = File(...), user: User = Depends(studio), db: Session = Depends(get_db)):
    key = save_mask_upload(db, user.id, file)
    db.commit()
    return {"key": key, "url": files.signed_url(key)}


# ---------------------------------------------------------------- images
@router.get("/assets/images")
def list_images(model_id: uuid.UUID | None = None, project_id: uuid.UUID | None = None, favorite: bool | None = None,
                tag: str | None = None, kind: str | None = None, job_id: uuid.UUID | None = None,
                limit: int = Query(60, le=300), offset: int = 0, user: User = Depends(studio), db: Session = Depends(get_db)):
    stmt = select(GeneratedImage).where(GeneratedImage.org_id == user.org_id, GeneratedImage.is_deleted.is_(False))
    if model_id:
        stmt = stmt.where(GeneratedImage.model_id == model_id)
    if project_id:
        stmt = stmt.where(GeneratedImage.project_id == project_id)
    if favorite is not None:
        stmt = stmt.where(GeneratedImage.is_favorite.is_(favorite))
    if kind:
        stmt = stmt.where(GeneratedImage.kind == kind)
    if job_id:
        stmt = stmt.where(GeneratedImage.job_id == job_id)
    rows = db.scalars(stmt.order_by(GeneratedImage.created_at.desc()).limit(limit if not tag else 1000).offset(offset)).all()
    if tag:  # JSON containment differs per dialect; filter in Python for portability
        rows = [r for r in rows if tag in (r.tags or [])][:limit]
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {"items": [S.image(i) for i in rows], "total": total}


@router.get("/assets/images/{image_id}")
def get_image(image_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    img = get_owned(db, GeneratedImage, image_id, user)
    job = db.get(GenerationJob, img.job_id) if img.job_id else None
    lineage = []
    cur = img
    while cur.parent_image_id and len(lineage) < 20:
        cur = db.get(GeneratedImage, cur.parent_image_id)
        if cur is None:
            break
        lineage.append(S.image(cur))
    return S.image(img) | {"job": S.job(job) if job else None, "lineage": lineage}


@router.patch("/assets/images/{image_id}")
def update_image(image_id: uuid.UUID, body: ImageUpdateIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    img = get_owned(db, GeneratedImage, image_id, user)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(img, k, v)
    db.commit()
    return S.image(img)


@router.delete("/assets/images/{image_id}", status_code=204)
def delete_image(image_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    img = get_owned(db, GeneratedImage, image_id, user)
    img.is_deleted = True  # soft delete; purge job removes storage objects
    db.commit()


@router.post("/assets/images/export")
def export_images(body: ExportIn, request: Request, user: User = Depends(studio), db: Session = Depends(get_db)):
    """ZIP export. Every file carries an AI-generated label in metadata plus a manifest.json."""
    imgs = [get_owned(db, GeneratedImage, i, user) for i in body.image_ids]
    storage = get_storage()
    buf = io.BytesIO()
    manifest = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, img in enumerate(imgs, 1):
            raw = storage.get(img.storage_key)
            pil = Image.open(io.BytesIO(raw))
            out = io.BytesIO()
            name = f"{n:04d}_{img.id.hex[:8]}.{ 'jpg' if body.format == 'jpeg' else body.format}"
            label = {"ai_generated": "true", "generator": "AI Human Model Studio", "image_id": str(img.id)}
            if body.format == "png":
                info = PngImagePlugin.PngInfo()
                for k, v in label.items():
                    info.add_text(k, v)
                pil.save(out, "PNG", pnginfo=info)
            elif body.format == "jpeg":
                exif = Image.Exif()
                exif[0x010E] = "AI-generated image (AI Human Model Studio)"  # ImageDescription
                exif[0x0131] = "AI Human Model Studio"  # Software
                pil.convert("RGB").save(out, "JPEG", quality=95, exif=exif)
            else:
                pil.save(out, "WEBP", quality=95)
            z.writestr(name, out.getvalue())
            entry = {"file": name, "image_id": str(img.id), "ai_generated": True, "created_at": img.created_at.isoformat()}
            if body.include_metadata:
                job = db.get(GenerationJob, img.job_id) if img.job_id else None
                entry |= {"seed": img.seed, "quality": img.quality, "tags": img.tags,
                          "prompt": job.parameters.prompt if job and job.parameters else None}
            manifest.append(entry)
        z.writestr("manifest.json", json.dumps({"label": "All images in this archive are AI-generated.",
                                                "exported_at": datetime.now(UTC).isoformat(), "items": manifest}, indent=2))
    audit(db, user.id, "images.export", None, request, count=len(imgs))
    db.commit()
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": 'attachment; filename="ims-export.zip"'})


# ---------------------------------------------------------------- editing
@router.post("/editor/edits", status_code=202)
def create_edit(body: EditIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    src_img = None
    if body.image_id:
        src_img = get_owned(db, GeneratedImage, body.image_id, user)
        source_key, w, h = src_img.storage_key, src_img.width, src_img.height
    elif body.upload_key:
        _own_key(user, body.upload_key)
        source_key = body.upload_key
        with Image.open(io.BytesIO(get_storage().get(source_key))) as im:
            w, h = im.size
    else:
        raise HTTPException(422, "Provide image_id or upload_key")
    if body.operation in MASK_REQUIRED and not body.mask_key:
        raise HTTPException(422, f"{body.operation} requires a mask")
    if body.mask_key:
        _own_key(user, body.mask_key)
    if body.operation == "outpaint" and not any(int(v) > 0 for v in body.expand.values()):
        raise HTTPException(422, "outpaint requires at least one positive expand value")
    if body.operation == "replace_background" and not (body.background or body.prompt):
        raise HTTPException(422, "replace_background requires a background description")
    out_w, out_h = w, h
    if body.operation == "outpaint":
        out_w = w + int(body.expand.get("left", 0)) + int(body.expand.get("right", 0))
        out_h = h + int(body.expand.get("top", 0)) + int(body.expand.get("bottom", 0))
        if max(out_w, out_h) > 2560:
            raise HTTPException(422, "Outpainted canvas too large (max 2560px)")
    if body.operation == "upscale" and max(w, h) * body.scale > 6144:
        raise HTTPException(422, "Upscaled image would exceed 6144px")
    job = jobs.enqueue(
        db, user, EDIT_JOB_TYPES[body.operation], prompt=body.prompt or body.background or "",
        negative_prompt=body.negative_prompt, user_prompt=body.prompt,
        inputs={"source_key": source_key, "mask_key": body.mask_key}, width=out_w, height=out_h, strength=body.strength,
        num_images=body.num_images, steps=body.steps,
        seed=body.seed if body.seed is not None else random.randint(0, 2**32 - 1),
        model_id=src_img.model_id if src_img else None, project_id=src_img.project_id if src_img else None,
        extra={"operation": body.operation, "scale": body.scale, "expand": body.expand, "background": body.background,
               "lighting": body.lighting, "parent_image_id": str(src_img.id) if src_img else None,
               "purpose": "edit"}, commit=False)
    edit = ImageEdit(owner_id=user.id, org_id=user.org_id, source_image_id=src_img.id if src_img else None,
                     source_upload_key=None if src_img else source_key, job_id=job.id, operation=body.operation,
                     mask_key=body.mask_key, params=body.model_dump(mode="json", exclude={"image_id", "upload_key", "mask_key"}))
    db.add(edit)
    db.commit()
    jobs.notify_workers(job)
    return S.job(job) | {"edit_id": str(edit.id)}


@router.get("/editor/edits")
def list_edits(image_id: uuid.UUID | None = None, user: User = Depends(studio), db: Session = Depends(get_db)):
    stmt = select(ImageEdit).where(ImageEdit.org_id == user.org_id)
    if image_id:
        stmt = stmt.where(or_(ImageEdit.source_image_id == image_id, ImageEdit.result_image_id == image_id))
    rows = db.scalars(stmt.order_by(ImageEdit.created_at.desc()).limit(200)).all()
    return [{"id": str(e.id), "operation": e.operation, "params": e.params, "job_id": str(e.job_id) if e.job_id else None,
             "source_image_id": str(e.source_image_id) if e.source_image_id else None,
             "result_image_id": str(e.result_image_id) if e.result_image_id else None,
             "created_at": e.created_at.isoformat()} for e in rows]


# ---------------------------------------------------------------- jobs (user view)
@router.get("/generation/jobs")
def list_jobs(status: str | None = None, active: bool = False, limit: int = Query(50, le=200), user: User = Depends(studio),
              db: Session = Depends(get_db)):
    from app.models import JobStatus

    stmt = select(GenerationJob).where(GenerationJob.org_id == user.org_id)
    if active:
        stmt = stmt.where(GenerationJob.status.in_([JobStatus.queued, JobStatus.running]))
    elif status:
        stmt = stmt.where(GenerationJob.status == JobStatus(status))
    return [S.job(j) for j in db.scalars(stmt.order_by(GenerationJob.created_at.desc()).limit(limit)).unique().all()]


@router.get("/generation/jobs/{job_id}")
def get_job(job_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    j = get_owned(db, GenerationJob, job_id, user)
    imgs = db.scalars(select(GeneratedImage).where(GeneratedImage.job_id == j.id).order_by(GeneratedImage.created_at)).all()
    return S.job(j, imgs)


@router.post("/generation/jobs/{job_id}/cancel")
def cancel_job(job_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    from app.models import JobStatus

    j = get_owned(db, GenerationJob, job_id, user)
    if j.status in (JobStatus.queued, JobStatus.running):
        if j.status == JobStatus.queued:
            jobs.refund(db, j, "cancelled before start")
        j.cancel_requested = True  # running workers see this on their next progress/heartbeat call
        j.status, j.message, j.finished_at = JobStatus.cancelled, "Cancelled by user", datetime.now(UTC)
        db.commit()
    return S.job(j)


# ---------------------------------------------------------------- projects
def _project_counts(db: Session, p: Project) -> dict:
    return {"asset_count": db.scalar(select(func.count(ProjectAsset.id)).where(ProjectAsset.project_id == p.id)) or 0,
            "image_count": db.scalar(select(func.count(GeneratedImage.id)).where(GeneratedImage.project_id == p.id,
                                                                                GeneratedImage.is_deleted.is_(False))) or 0,
            "model_count": db.scalar(select(func.count(ModelProfile.id)).where(ModelProfile.project_id == p.id)) or 0}


def _revise(p: Project, user: User, action: str) -> None:
    p.revision += 1
    p.revision_log = [*p.revision_log, {"rev": p.revision, "action": action, "by": str(user.id),
                                        "at": datetime.now(UTC).isoformat()}][-100:]


@router.get("/projects")
def list_projects(archived: bool = False, q: str | None = Query(None, max_length=100), tag: str | None = None,
                  user: User = Depends(studio), db: Session = Depends(get_db)):
    stmt = select(Project).where(Project.org_id == user.org_id, Project.archived.is_(archived))
    if q:
        stmt = stmt.where(or_(Project.name.ilike(f"%{q}%"), Project.description.ilike(f"%{q}%")))
    rows = db.scalars(stmt.order_by(Project.updated_at.desc())).all()
    if tag:
        rows = [p for p in rows if tag in (p.tags or [])]
    return [S.project(p, _project_counts(db, p)) for p in rows]


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, request: Request, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = Project(owner_id=user.id, org_id=user.org_id, **body.model_dump(), revision_log=[{"rev": 1, "action": "created",
                                                                       "at": datetime.now(UTC).isoformat()}])
    db.add(p)
    db.flush()
    audit(db, user.id, "project.create", p, request)
    db.commit()
    return S.project(p, _project_counts(db, p))


@router.get("/projects/{project_id}")
def get_project(project_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    folders = db.scalars(select(ProjectFolder).where(ProjectFolder.project_id == p.id).order_by(ProjectFolder.name)).all()
    return S.project(p, _project_counts(db, p)) | {
        "folders": [{"id": str(f.id), "name": f.name, "parent_id": str(f.parent_id) if f.parent_id else None} for f in folders]}


@router.patch("/projects/{project_id}")
def update_project(project_id: uuid.UUID, body: ProjectUpdateIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    data = body.model_dump(exclude_none=True)
    for k, v in data.items():
        setattr(p, k, v)
    _revise(p, user, "updated " + ", ".join(data))
    db.commit()
    return S.project(p, _project_counts(db, p))


@router.post("/projects/{project_id}/duplicate", status_code=201)
def duplicate_project(project_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    src = get_owned(db, Project, project_id, user)
    p = Project(owner_id=user.id, org_id=user.org_id, name=f"{src.name} (copy)", description=src.description, tags=list(src.tags),
                saved_settings=dict(src.saved_settings),
                revision_log=[{"rev": 1, "action": f"duplicated from {src.id}", "at": datetime.now(UTC).isoformat()}])
    db.add(p)
    db.flush()
    folder_map = {}
    for f in db.scalars(select(ProjectFolder).where(ProjectFolder.project_id == src.id)
                        .order_by(ProjectFolder.created_at)).all():
        nf = ProjectFolder(project_id=p.id, name=f.name, parent_id=folder_map.get(f.parent_id))
        db.add(nf)
        db.flush()
        folder_map[f.id] = nf.id
    for a in db.scalars(select(ProjectAsset).where(ProjectAsset.project_id == src.id)).all():
        db.add(ProjectAsset(project_id=p.id, folder_id=folder_map.get(a.folder_id), image_id=a.image_id,
                            upload_key=a.upload_key, kind=a.kind, tags=list(a.tags), note=a.note))
    db.commit()
    return S.project(p, _project_counts(db, p))


@router.post("/projects/{project_id}/archive")
def archive_project(project_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    p.archived = True
    _revise(p, user, "archived")
    db.commit()
    return S.project(p)


@router.post("/projects/{project_id}/unarchive")
def unarchive_project(project_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    p.archived = False
    _revise(p, user, "unarchived")
    db.commit()
    return S.project(p)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: uuid.UUID, request: Request, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    audit(db, user.id, "project.delete", p, request, name=p.name)
    db.delete(p)
    db.commit()


@router.post("/projects/{project_id}/folders", status_code=201)
def create_folder(project_id: uuid.UUID, body: FolderIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    if body.parent_id:
        parent = db.get(ProjectFolder, body.parent_id)
        if parent is None or parent.project_id != p.id:
            raise HTTPException(404, "Parent folder not found")
    f = ProjectFolder(project_id=p.id, name=body.name, parent_id=body.parent_id)
    db.add(f)
    _revise(p, user, f"folder '{body.name}' created")
    db.commit()
    return {"id": str(f.id), "name": f.name, "parent_id": str(f.parent_id) if f.parent_id else None}


@router.patch("/projects/{project_id}/folders/{folder_id}")
def rename_folder(project_id: uuid.UUID, folder_id: uuid.UUID, body: FolderIn, user: User = Depends(studio),
                  db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    f = db.get(ProjectFolder, folder_id)
    if f is None or f.project_id != p.id:
        raise HTTPException(404, "Folder not found")
    f.name = body.name
    db.commit()
    return {"id": str(f.id), "name": f.name, "parent_id": str(f.parent_id) if f.parent_id else None}


@router.delete("/projects/{project_id}/folders/{folder_id}", status_code=204)
def delete_folder(project_id: uuid.UUID, folder_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    f = db.get(ProjectFolder, folder_id)
    if f is None or f.project_id != p.id:
        raise HTTPException(404, "Folder not found")
    db.delete(f)
    _revise(p, user, f"folder '{f.name}' deleted")
    db.commit()


@router.get("/projects/{project_id}/assets")
def list_assets(project_id: uuid.UUID, folder_id: uuid.UUID | None = None, tag: str | None = None,
                q: str | None = None, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    stmt = select(ProjectAsset).where(ProjectAsset.project_id == p.id)
    if folder_id:
        stmt = stmt.where(ProjectAsset.folder_id == folder_id)
    rows = db.scalars(stmt.order_by(ProjectAsset.created_at.desc())).all()
    if tag:
        rows = [a for a in rows if tag in (a.tags or [])]
    if q:
        rows = [a for a in rows if q.lower() in (a.note or "").lower() or any(q.lower() in t.lower() for t in a.tags or [])]
    out = []
    for a in rows:
        img = db.get(GeneratedImage, a.image_id) if a.image_id else None
        out.append({"id": str(a.id), "folder_id": str(a.folder_id) if a.folder_id else None, "kind": a.kind,
                    "tags": a.tags, "note": a.note, "created_at": a.created_at.isoformat(),
                    "image": S.image(img) if img else None, "upload_url": files.signed_url(a.upload_key)})
    return out


@router.post("/projects/{project_id}/assets", status_code=201)
def add_assets(project_id: uuid.UUID, body: AssetIn, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    if body.folder_id:
        f = db.get(ProjectFolder, body.folder_id)
        if f is None or f.project_id != p.id:
            raise HTTPException(404, "Folder not found")
    added = 0
    for iid in body.image_ids:
        img = get_owned(db, GeneratedImage, iid, user)
        exists = db.scalar(select(ProjectAsset).where(ProjectAsset.project_id == p.id, ProjectAsset.image_id == img.id))
        if exists:
            exists.folder_id = body.folder_id or exists.folder_id
            continue
        db.add(ProjectAsset(project_id=p.id, image_id=img.id, folder_id=body.folder_id, tags=body.tags, kind=img.kind))
        added += 1
    _revise(p, user, f"added {added} assets")
    db.commit()
    return {"added": added}


@router.patch("/projects/{project_id}/assets/{asset_id}")
def update_asset(project_id: uuid.UUID, asset_id: uuid.UUID, body: AssetUpdateIn, user: User = Depends(studio),
                 db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    a = db.get(ProjectAsset, asset_id)
    if a is None or a.project_id != p.id:
        raise HTTPException(404, "Asset not found")
    if body.clear_folder:
        a.folder_id = None
    elif body.folder_id:
        a.folder_id = body.folder_id
    if body.tags is not None:
        a.tags = body.tags
    if body.note is not None:
        a.note = body.note
    db.commit()
    return {"id": str(a.id), "folder_id": str(a.folder_id) if a.folder_id else None, "tags": a.tags, "note": a.note}


@router.delete("/projects/{project_id}/assets/{asset_id}", status_code=204)
def remove_asset(project_id: uuid.UUID, asset_id: uuid.UUID, user: User = Depends(studio), db: Session = Depends(get_db)):
    p = get_owned(db, Project, project_id, user)
    a = db.get(ProjectAsset, asset_id)
    if a is None or a.project_id != p.id:
        raise HTTPException(404, "Asset not found")
    db.delete(a)
    _revise(p, user, "removed asset")
    db.commit()


@router.get("/assets/search")
def global_search(q: str = Query(..., min_length=1, max_length=100), user: User = Depends(studio),
                  db: Session = Depends(get_db)):
    like = f"%{q}%"
    models = db.scalars(select(ModelProfile).where(ModelProfile.org_id == user.org_id,
                                                   or_(ModelProfile.name.ilike(like), ModelProfile.model_code.ilike(like)))
                        .limit(10)).all()
    projects = db.scalars(select(Project).where(Project.org_id == user.org_id, Project.name.ilike(like)).limit(10)).all()
    return {"models": [S.model_profile(m) for m in models], "projects": [S.project(p) for p in projects]}
