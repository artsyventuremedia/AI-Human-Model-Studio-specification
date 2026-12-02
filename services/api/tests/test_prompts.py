from app.services.presets import BUILTIN_CATEGORIES
from app.services.prompts import TOKEN_BUDGET, build_prompt, estimate_tokens

FULL = {"age": 30, "skin_tone": "deep brown", "complexion": "radiant", "face_shape": "heart", "facial_features":
        "high cheekbones", "eye_color": "hazel", "hair_color": "auburn", "hair_length": "long", "hairstyle": "loose waves",
        "body_build": "athletic", "height": "tall", "expression": "confident", "makeup": "soft glam",
        "pose": "walking", "framing": "full_body", "lens": "85mm", "lighting": "golden_hour", "depth_of_field": "shallow"}


def test_prompts_fit_clip_window_and_keep_priorities():
    for c in BUILTIN_CATEGORIES:
        p, neg = build_prompt({**c["default_attributes"], **FULL}, gender="male", user_prompt="holding a coffee cup",
                              category_template=c["prompt_template"], scene="luxury_hotel")
        assert estimate_tokens(p) <= TOKEN_BUDGET, (c["slug"], estimate_tokens(p))
        assert p.startswith("a 30-year-old adult man, holding a coffee cup")  # subject + user intent first
        assert c["prompt_template"].split(",")[0].strip() in p  # category look survives
        assert "underage" in neg


def test_user_intent_always_kept_even_if_long():
    long = "standing beside a vintage red convertible car parked on a cobblestone street in Rome at dusk"
    p, _ = build_prompt(FULL, gender="female", user_prompt=long)
    assert long in p
