import io

import numpy as np
from PIL import Image, ImageDraw

from ims_ai.editing import Editor
from ims_ai.labeling import DIGITAL_SOURCE_TYPE, read_png_labels, to_labeled_jpeg, to_labeled_png, visible_watermark
from ims_ai.segmentation import Segmenter


def test_png_labels_present():
    data = to_labeled_png(Image.new("RGB", (64, 64), "white"), {"job_id": "j1", "seed": 7})
    labels = read_png_labels(data)
    assert labels["ai_generated"] == "true"
    assert labels["digital_source_type"] == DIGITAL_SOURCE_TYPE
    assert labels["job_id"] == "j1" and labels["seed"] == "7"
    assert "trainedAlgorithmicMedia" in labels["XML:com.adobe.xmp"]


def test_jpeg_exif_label():
    data = to_labeled_jpeg(Image.new("RGB", (64, 64), "white"), {"job_id": "j2"})
    exif = Image.open(io.BytesIO(data)).getexif()
    assert exif[0x010E] == "AI-generated image"


def test_visible_watermark_changes_corner_only():
    img = Image.new("RGB", (400, 300), (200, 200, 200))
    wm = visible_watermark(img)
    a, b = np.asarray(img), np.asarray(wm)
    assert (a[:100, :100] == b[:100, :100]).all()
    assert (a[-40:, -150:] != b[-40:, -150:]).any()


def test_hue_shift_only_changes_masked_region():
    img = Image.new("RGB", (100, 100), (200, 30, 30))
    mask = Image.new("L", (100, 100), 0)
    ImageDraw.Draw(mask).rectangle((0, 0, 49, 99), fill=255)
    out = np.asarray(Editor.hue_shift_region(img, mask, "#1e3cc8"))
    left, right = out[50, 10], out[50, 90]
    assert left[2] > left[0]  # recoloured towards blue
    assert tuple(right) == (200, 30, 30)  # untouched


def test_garment_mask_band_from_person_silhouette():
    person = Image.new("L", (100, 200), 0)
    ImageDraw.Draw(person).rectangle((30, 0, 70, 199), fill=255)
    top = np.asarray(Segmenter.garment_mask_from_person(person, "top", dilate=0)) > 0
    bottom = np.asarray(Segmenter.garment_mask_from_person(person, "bottom", dilate=0)) > 0
    assert top[60, 50] and not top[10, 50] and not top[150, 50]
    assert bottom[150, 50] and not bottom[60, 50]
    assert not top[60, 10]  # outside silhouette
