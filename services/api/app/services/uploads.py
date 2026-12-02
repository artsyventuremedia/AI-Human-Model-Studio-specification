"""Secure image upload handling: size limits, magic-byte/Pillow validation, re-encoding (strips EXIF/GPS)."""
import hashlib
import io
import uuid

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.storage import get_storage
from app.models import StorageRecord

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


def _read_limited(file: UploadFile) -> bytes:
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File exceeds {get_settings().max_upload_mb} MB limit")
    if not data:
        raise HTTPException(400, "Empty file")
    from app.services.malware import ensure_clean

    ensure_clean(data)  # scan the ORIGINAL bytes before any parsing
    return data


def sanitize_image(data: bytes, keep_alpha: bool = True) -> tuple[bytes, int, int]:
    Image.MAX_IMAGE_PIXELS = get_settings().max_image_pixels
    try:
        probe = Image.open(io.BytesIO(data))
        fmt = probe.format
        probe.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as e:
        raise HTTPException(400, f"Invalid or unsafe image: {e.__class__.__name__}") from e
    if fmt not in ALLOWED_FORMATS:
        raise HTTPException(415, f"Unsupported image format {fmt}; allowed: {', '.join(sorted(ALLOWED_FORMATS))}")
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    mode = "RGBA" if keep_alpha and img.mode in ("RGBA", "LA", "P") else "RGB"
    img = img.convert(mode)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)  # re-encode: drops metadata and any trailing payloads
    return out.getvalue(), img.width, img.height


def store_bytes(db: Session, user_id: uuid.UUID, data: bytes, purpose: str, content_type: str = "image/png",
                ext: str = "png") -> str:
    key = f"{purpose}/{user_id}/{uuid.uuid4().hex}.{ext}"
    get_storage().put(key, data, content_type)
    db.add(StorageRecord(user_id=user_id, storage_key=key, size_bytes=len(data), content_type=content_type,
                         purpose=purpose, sha256=hashlib.sha256(data).hexdigest()))
    return key


def save_image_upload(db: Session, user_id: uuid.UUID, file: UploadFile, purpose: str) -> tuple[str, int, int]:
    data = _read_limited(file)
    clean, w, h = sanitize_image(data)
    return store_bytes(db, user_id, clean, purpose), w, h


def save_mask_upload(db: Session, user_id: uuid.UUID, file: UploadFile) -> str:
    data = _read_limited(file)
    clean, _, _ = sanitize_image(data, keep_alpha=False)
    img = Image.open(io.BytesIO(clean)).convert("L")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return store_bytes(db, user_id, out.getvalue(), "mask")


def save_document_upload(db: Session, user_id: uuid.UUID, file: UploadFile) -> str:
    data = _read_limited(file)
    if data[:5] == b"%PDF-":
        return store_bytes(db, user_id, data, "consent", "application/pdf", "pdf")
    clean, _, _ = sanitize_image(data)
    return store_bytes(db, user_id, clean, "consent")
