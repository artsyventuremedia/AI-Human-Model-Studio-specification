"""Built-in categories, scenes, poses, camera, lighting and editing presets."""

BUILTIN_CATEGORIES = [
    {
        "slug": "fashion-influencer",
        "name": "Fashion / Instagram Influencer",
        "description": "Trend-forward lifestyle portraits with social-media polish.",
        "prompt_template": "trendy fashion influencer, instagram aesthetic, stylish outfit, confident natural pose, "
                           "candid lifestyle photo, soft natural light, shallow depth of field",
        "negative_prompt": "stiff pose, studio catalogue look",
        "default_attributes": {"photography_style": "lifestyle", "lighting": "golden_hour", "background": "city_cafe",
                               "clothing": "contemporary streetwear outfit", "makeup": "soft glam", "expression": "warm smile"},
    },
    {
        "slug": "corporate",
        "name": "Professional Corporate Model",
        "description": "Clean business headshots and office imagery.",
        "prompt_template": "professional corporate portrait, business attire, approachable confident expression, "
                           "modern office, clean composition, even soft lighting",
        "negative_prompt": "casual clothing, messy background",
        "default_attributes": {"photography_style": "corporate_headshot", "lighting": "softbox", "background": "modern_office",
                               "clothing": "tailored navy business suit", "makeup": "natural", "expression": "confident smile"},
    },
    {
        "slug": "indian-ethnic",
        "name": "Indian Ethnic Model",
        "description": "Traditional and fusion Indian wear: sarees, lehengas, kurtas, sherwanis.",
        "prompt_template": "indian ethnic fashion, traditional indian attire, intricate embroidery, elegant jewellery, "
                           "rich colours, graceful pose",
        "negative_prompt": "western clothing, costume-like, culturally inaccurate",
        "default_attributes": {"photography_style": "editorial", "lighting": "warm_window", "background": "heritage_haveli",
                               "clothing": "silk saree with zari border", "makeup": "kajal and bold lip",
                               "accessories": "kundan jhumka earrings", "expression": "serene"},
    },
    {
        "slug": "luxury-fashion",
        "name": "Luxury Fashion Model",
        "description": "High-end editorial with couture styling.",
        "prompt_template": "luxury high fashion editorial, couture garment, dramatic elegant pose, magazine cover quality, "
                           "refined styling, sophisticated set",
        "negative_prompt": "cheap fabric, amateur photo",
        "default_attributes": {"photography_style": "editorial", "lighting": "rembrandt", "background": "luxury_hotel",
                               "clothing": "black couture evening gown", "makeup": "editorial glam", "expression": "poised"},
    },
    {
        "slug": "brand-ambassador",
        "name": "AI Brand Ambassador",
        "description": "Consistent, friendly brand face for campaigns and product placement.",
        "prompt_template": "brand ambassador portrait, friendly trustworthy expression, clean modern styling, "
                           "advertising photography, bright commercial lighting",
        "negative_prompt": "moody, aggressive",
        "default_attributes": {"photography_style": "commercial", "lighting": "high_key", "background": "seamless_studio",
                               "clothing": "smart casual outfit in brand colours", "makeup": "fresh natural", "expression": "bright smile"},
    },
    {
        "slug": "ecommerce",
        "name": "E-commerce Clothing Model",
        "description": "Catalogue-ready full-body shots on clean backgrounds, garment-first.",
        "prompt_template": "e-commerce catalogue photo, full body, neutral standing pose, garment clearly visible, "
                           "plain light grey seamless background, even shadowless lighting, sharp focus",
        "negative_prompt": "busy background, cropped garment, dramatic shadows, motion blur",
        "default_attributes": {"photography_style": "catalogue", "lighting": "high_key", "background": "seamless_light_grey",
                               "framing": "full_body", "expression": "neutral pleasant"},
    },
]

SCENES = {
    "studio": "professional photo studio, seamless backdrop, controlled studio lighting",
    "outdoor": "outdoor natural setting, park with greenery, natural daylight",
    "street_fashion": "urban street, city sidewalk, street style photography",
    "corporate_office": "modern glass-walled corporate office, desks and plants",
    "luxury_hotel": "luxury five-star hotel lobby, marble floors, chandeliers",
    "runway_editorial": "fashion runway, catwalk lights, editorial magazine style",
    "traditional_indian": "traditional Indian setting, ornate haveli courtyard, marigold decorations, carved arches",
    "product_advertising": "clean advertising set, product hero composition, commercial lighting",
    "lifestyle": "cozy lifestyle interior, candid everyday moment, warm ambience",
    "travel": "scenic travel destination, landmark backdrop, vacation atmosphere",
}

POSES = {
    "standing_front": "standing facing camera, relaxed arms",
    "standing_three_quarter": "standing in three-quarter view, weight on one leg",
    "walking": "mid-stride walking toward camera",
    "hands_on_hips": "standing with hands on hips, confident",
    "seated": "seated elegantly on a chair",
    "leaning": "leaning casually against a wall",
    "over_shoulder": "looking back over the shoulder",
    "arms_crossed": "arms crossed, professional stance",
    "headshot": "head and shoulders portrait",
    "back_view": "standing with back to camera, looking away",
    "side_profile": "full side profile view",
}

CAMERA_ANGLES = {
    "eye_level": "eye-level shot", "low_angle": "low angle shot", "high_angle": "high angle shot",
    "dutch": "dutch tilt angle", "overhead": "overhead shot",
}
FRAMINGS = {
    "close_up": "close-up portrait", "head_shoulders": "head and shoulders", "half_body": "half-body shot",
    "three_quarter": "three-quarter length shot", "full_body": "full-body shot",
}
LENSES = {
    "24mm": "24mm wide-angle lens", "35mm": "35mm lens", "50mm": "50mm lens", "85mm": "85mm portrait lens",
    "135mm": "135mm telephoto lens",
}
LIGHTING = {
    "natural": "natural daylight", "golden_hour": "golden hour sunlight", "softbox": "soft diffused softbox lighting",
    "rembrandt": "rembrandt lighting", "high_key": "bright high-key lighting", "low_key": "moody low-key lighting",
    "rim": "rim lighting", "neon": "neon city lights", "warm_window": "warm window light", "overcast": "soft overcast light",
}
DEPTH_OF_FIELD = {"shallow": "shallow depth of field, creamy bokeh, f/1.8", "medium": "f/4", "deep": "deep focus, f/11"}
COMPOSITIONS = {
    "centered": "centered composition", "rule_of_thirds": "rule of thirds composition",
    "negative_space": "generous negative space for text", "symmetrical": "symmetrical composition",
}
PHOTOGRAPHY_STYLES = {
    "lifestyle": "lifestyle photography", "editorial": "fashion editorial photography", "catalogue": "catalogue product photography",
    "corporate_headshot": "corporate headshot photography", "commercial": "commercial advertising photography",
    "street": "street style photography", "film": "35mm film photography, subtle grain", "beauty": "beauty close-up photography",
}

PRESETS_PAYLOAD = {
    "scenes": SCENES, "poses": POSES, "camera_angles": CAMERA_ANGLES, "framings": FRAMINGS, "lenses": LENSES,
    "lighting": LIGHTING, "depth_of_field": DEPTH_OF_FIELD, "compositions": COMPOSITIONS,
    "photography_styles": PHOTOGRAPHY_STYLES,
}
