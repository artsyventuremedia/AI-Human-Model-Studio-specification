"""Compose diffusion prompts from structured attributes + natural-language input."""
from app.services import presets
from app.services.moderation import SAFETY_NEGATIVE

QUALITY_POSITIVE = "photorealistic, ultra detailed skin texture, sharp focus, professional photography, 8k"
QUALITY_NEGATIVE = ("cartoon, anime, 3d render, illustration, painting, lowres, blurry, bad anatomy, extra fingers, "
                    "mutated hands, extra limbs, asymmetrical eyes, plastic skin, oversaturated, jpeg artifacts")

# Ordered: attribute key -> phrase template.
_ATTRIBUTE_TEMPLATES: list[tuple[str, str]] = [
    ("regional_style", "{} features"),
    ("skin_tone", "{} skin tone"),
    ("complexion", "{} complexion"),
    ("face_shape", "{} face shape"),
    ("facial_features", "{}"),
    ("eye_color", "{} eyes"),
    ("hair_color", "{} hair"),
    ("hair_length", "{} length hair"),
    ("hairstyle", "{} hairstyle"),
    ("facial_hair", "{}"),
    ("body_build", "{} build"),
    ("height", "{} stature"),
    ("expression", "{} expression"),
    ("clothing", "wearing {}"),
    ("accessories", "with {}"),
    ("makeup", "{} makeup"),
    ("grooming", "{} grooming"),
]


TOKEN_BUDGET = 68  # CLIP context is 77 incl. BOS/EOS; margin because the estimate can undercount real BPE tokens


def estimate_tokens(text: str) -> int:
    """Conservative CLIP BPE estimate: words + punctuation, long words count double."""
    import re

    return sum(2 if len(t) > 9 else 1 for t in re.findall(r"\w+|[^\w\s]", text))


def _lookup(table: dict, key: str | None) -> str | None:
    if not key:
        return None
    return table.get(key, key.replace("_", " "))


def subject_phrase(attrs: dict, gender: str | None) -> str:
    age = attrs.get("age")
    g = {"female": "woman", "male": "man"}.get(gender or attrs.get("gender", ""), "adult person")
    return f"a {age}-year-old adult {g}" if age else f"an adult {g}"


def build_prompt(
    attributes: dict,
    *,
    gender: str | None = None,
    user_prompt: str = "",
    category_template: str = "",
    category_negative: str = "",
    base_prompt: str = "",
    lora_trigger: str | None = None,
    scene: str | None = None,
    extra_negative: str = "",
) -> tuple[str, str]:
    a = {k: v for k, v in (attributes or {}).items() if v not in (None, "", [])}
    # (priority, phrase): lower number = more important. CLIP text encoders only see ~77 tokens, so phrases are
    # admitted by priority within TOKEN_BUDGET and the least important ones (generic quality tags) are dropped first.
    ranked: list[tuple[float, str]] = []
    if lora_trigger:
        ranked.append((0, lora_trigger))
    ranked.append((0, subject_phrase(a, gender)))
    if user_prompt:
        ranked.append((1, user_prompt.strip()))
    if base_prompt:
        ranked.append((2, base_prompt))
    for i, (key, tpl) in enumerate(_ATTRIBUTE_TEMPLATES):
        if key in a and isinstance(a[key], str):
            prio = 2.5 if key in ("clothing", "accessories") else 3 + i / 100
            ranked.append((prio, tpl.format(a[key].replace("_", " "))))
    scene_phrase = _lookup(presets.SCENES, scene) if scene else None
    if scene_phrase:
        ranked.append((4, scene_phrase))
    elif a.get("background"):
        ranked.append((6, f"{a['background'].replace('_', ' ')} background"))
    for i, phrase in enumerate(x.strip() for x in category_template.split(",") if x.strip()):
        ranked.append((2.9 if i == 0 else 5 + i / 10, phrase))  # leading category phrase defines the look: rank it above fine appearance details
    for i, (key, table) in enumerate((
        ("pose", presets.POSES), ("framing", presets.FRAMINGS), ("lighting", presets.LIGHTING),
        ("camera_angle", presets.CAMERA_ANGLES), ("lens", presets.LENSES), ("depth_of_field", presets.DEPTH_OF_FIELD),
        ("composition", presets.COMPOSITIONS), ("photography_style", presets.PHOTOGRAPHY_STYLES),
    )):
        phrase = _lookup(table, a.get(key))
        if phrase:
            ranked.append((4.5 + i / 10, phrase))
    for i, phrase in enumerate(x.strip() for x in QUALITY_POSITIVE.split(",")):
        ranked.append((8 + i / 10, phrase))

    seen, admitted, used = set(), [], 0
    for order, (prio, phrase) in sorted(enumerate(ranked), key=lambda t: (t[1][0], t[0])):
        key = phrase.lower()
        if key in seen:
            continue
        cost = estimate_tokens(phrase) + 1  # + separator
        if used + cost > TOKEN_BUDGET and prio > 1:  # subject + user intent are always kept
            continue
        seen.add(key)
        used += cost
        admitted.append((prio, order, phrase))
    prompt = ", ".join(p for _, _, p in sorted(admitted))
    negative = ", ".join(x for x in [category_negative, extra_negative, QUALITY_NEGATIVE, SAFETY_NEGATIVE] if x)
    return prompt, negative
