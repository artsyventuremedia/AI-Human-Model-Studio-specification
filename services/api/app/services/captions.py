"""Caption & content-idea generation that runs fully in-house.

Default: a deterministic template engine driven by the influencer's personality configuration.
Optional: an OpenAI-compatible *self-hosted* LLM endpoint (e.g. llama.cpp / vLLM on your own GPU) via
IMS_LOCAL_LLM_URL. No external service is required. Disclosure text is always appended.
"""
import json
import os
import random

import httpx

TONES = {
    "warm": {"openers": ["Little moments like this", "Feeling grateful for", "Slow mornings and", "Soft light,"],
             "closers": ["What's making you smile today?", "Sending good energy your way.", "Tell me your favourite in the comments."]},
    "bold": {"openers": ["No rules, just", "Turning heads with", "Main character energy:", "Built different:"],
             "closers": ["Who's in?", "Tag someone who needs to see this.", "Drop a 🔥 if you agree."]},
    "professional": {"openers": ["Excited to share", "A closer look at", "Behind the work:", "Today's focus:"],
                     "closers": ["Thoughts? Let's connect.", "Read more via the link in bio.", "What's your take?"]},
    "playful": {"openers": ["Okay but", "Plot twist:", "POV:", "Not me obsessing over"],
                "closers": ["Be honest — 1 or 2?", "Rate this look 1-10 👇", "Save this for later!"]},
    "elegant": {"openers": ["An ode to", "Quiet luxury in", "Timeless:", "Grace, defined by"],
                "closers": ["Elegance is a choice.", "Details make the difference.", "Which piece speaks to you?"]},
}
PLATFORM_LIMITS = {"instagram": 2200, "tiktok": 2200, "linkedin": 3000, "x": 280, "facebook": 5000, "pinterest": 500}


def _hashtags(themes: list[str], base: list[str], topic: str, n: int = 8) -> list[str]:
    words = [w.strip("#").lower() for w in base] + [t.replace(" ", "").lower() for t in themes]
    words += [w.lower() for w in topic.split() if len(w) > 3 and w.isalpha()][:3]
    seen, out = set(), []
    for w in words:
        if w and w not in seen:
            seen.add(w)
            out.append("#" + w)
    return out[:n]


def _disclosure(influencer: dict, sponsored: bool) -> str:
    parts = []
    if sponsored:
        parts.append("#ad · Paid partnership")
    parts.append(influencer.get("disclosure_text") or "AI-generated virtual persona")
    return " | ".join(parts)


def generate_captions(influencer: dict, topic: str, *, platform: str = "instagram", count: int = 3,
                      call_to_action: str | None = None, brand: str | None = None, seed: int | None = None) -> list[dict]:
    llm = os.environ.get("IMS_LOCAL_LLM_URL")
    if llm:
        try:
            return _llm_captions(llm, influencer, topic, platform, count, call_to_action, brand)
        except Exception:  # noqa: BLE001 - fall back to templates if the self-hosted LLM is down
            pass
    rng = random.Random(seed if seed is not None else hash((topic, influencer.get("name"))))
    p = influencer.get("personality") or {}
    tone = TONES.get(p.get("tone", "warm"), TONES["warm"])
    emoji = {"none": "", "low": " ✨", "medium": " ✨💫", "high": " ✨💫🔥"}.get(p.get("emoji_level", "low"), " ✨")
    themes = influencer.get("content_themes") or []
    limit = PLATFORM_LIMITS.get(platform, 2200)
    out = []
    for i in range(count):
        opener = rng.choice(tone["openers"])
        closer = call_to_action or rng.choice(tone["closers"])
        theme = f" #{themes[i % len(themes)].replace(' ', '')}" if themes and platform != "linkedin" else ""
        brand_line = f" with {brand}" if brand else ""
        body = f"{opener} {topic.strip().rstrip('.')}{brand_line}.{emoji}\n\n{closer}{theme}"
        tags = _hashtags(themes, influencer.get("hashtags") or [], topic)
        text = f"{body}\n\n{' '.join(tags)}\n\n{_disclosure(influencer, bool(brand))}"
        out.append({"caption": text[:limit], "hashtags": tags, "platform": platform, "engine": "template"})
    return out


def _llm_captions(url, influencer, topic, platform, count, cta, brand) -> list[dict]:
    sys_prompt = ("You write social captions for a clearly-disclosed AI-generated virtual persona. Never claim to be a "
                  "real human, never fabricate personal experiences of product use, never make health or financial "
                  "claims. Return JSON list of strings.")
    user = json.dumps({"persona": {k: influencer.get(k) for k in ("name", "bio", "personality", "brand_positioning",
                                                                   "content_themes")},
                       "topic": topic, "platform": platform, "count": count, "call_to_action": cta, "brand": brand})
    r = httpx.post(f"{url.rstrip('/')}/v1/chat/completions", timeout=60,
                   json={"model": os.environ.get("IMS_LOCAL_LLM_MODEL", "local"), "temperature": 0.8,
                         "messages": [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user}]})
    r.raise_for_status()
    texts = json.loads(r.json()["choices"][0]["message"]["content"])
    tags = _hashtags(influencer.get("content_themes") or [], influencer.get("hashtags") or [], topic)
    return [{"caption": f"{t}\n\n{' '.join(tags)}\n\n{_disclosure(influencer, bool(brand))}", "hashtags": tags,
             "platform": platform, "engine": "local_llm"} for t in texts[:count]]


def content_ideas(influencer: dict, n: int = 8, seed: int | None = None) -> list[dict]:
    rng = random.Random(seed)
    themes = influencer.get("content_themes") or ["fashion", "lifestyle"]
    formats = [("carousel", "5-slide outfit breakdown"), ("reel", "15s transition look-change"),
               ("single", "hero portrait with story caption"), ("story", "3-frame behind-the-scenes"),
               ("carousel", "get-ready-with-me sequence"), ("reel", "walking shot with slow-motion detail"),
               ("single", "flat-lay plus on-model pairing"), ("story", "poll: which look for the weekend?")]
    scenes = ["street_fashion", "studio", "lifestyle", "travel", "luxury_hotel", "outdoor"]
    ideas = []
    for i in range(n):
        fmt, desc = formats[i % len(formats)]
        theme = themes[i % len(themes)]
        ideas.append({"title": f"{theme.title()}: {desc}", "format": fmt, "theme": theme,
                      "suggested_scene": rng.choice(scenes)})
    return ideas
