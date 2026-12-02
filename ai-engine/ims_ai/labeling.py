"""AI-generated content labelling: PNG text chunks / EXIF + optional visible watermark."""
from __future__ import annotations

import io
import json
from datetime import UTC, datetime

from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

GENERATOR = "AI Human Model Studio"
# IPTC digital source type for content created by a generative model.
DIGITAL_SOURCE_TYPE = "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"

XMP_TEMPLATE = """<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/"
 Iptc4xmpExt:DigitalSourceType="{dst}"/></rdf:RDF></x:xmpmeta>"""


def label_fields(meta: dict | None = None) -> dict[str, str]:
    fields = {"ai_generated": "true", "generator": GENERATOR, "digital_source_type": DIGITAL_SOURCE_TYPE,
              "created_at": datetime.now(UTC).isoformat()}
    for k, v in (meta or {}).items():
        fields[k] = v if isinstance(v, str) else json.dumps(v)
    return fields


def visible_watermark(img: Image.Image, text: str = "AI-generated") -> Image.Image:
    out = img.convert("RGBA")
    layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    size = max(12, out.width // 40)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", size)
    except OSError:
        font = ImageFont.load_default()
    bbox = d.textbbox((0, 0), text, font=font)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad = size // 2
    x, y = out.width - w - 2 * pad, out.height - h - 2 * pad
    d.rounded_rectangle((x - pad, y - pad, x + w + pad, y + h + pad), radius=pad, fill=(0, 0, 0, 110))
    d.text((x, y - bbox[1]), text, font=font, fill=(255, 255, 255, 220))
    return Image.alpha_composite(out, layer).convert(img.mode if img.mode in ("RGB", "RGBA") else "RGB")


def to_labeled_png(img: Image.Image, meta: dict | None = None, watermark: bool = False) -> bytes:
    if watermark:
        img = visible_watermark(img)
    info = PngImagePlugin.PngInfo()
    for k, v in label_fields(meta).items():
        info.add_text(k, v)
    info.add_itxt("XML:com.adobe.xmp", XMP_TEMPLATE.format(dst=DIGITAL_SOURCE_TYPE))
    buf = io.BytesIO()
    img.save(buf, "PNG", pnginfo=info)
    return buf.getvalue()


def to_labeled_jpeg(img: Image.Image, meta: dict | None = None, watermark: bool = False, quality: int = 95) -> bytes:
    if watermark:
        img = visible_watermark(img)
    exif = Image.Exif()
    exif[0x010E] = "AI-generated image"  # ImageDescription
    exif[0x0131] = GENERATOR  # Software
    exif[0x9286] = json.dumps(label_fields(meta))[:60000]  # UserComment (raw)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality, exif=exif)
    return buf.getvalue()


def read_png_labels(data: bytes) -> dict:
    return dict(Image.open(io.BytesIO(data)).text)
