"""Prompt-level moderation. Output-image safety checks run in the inference worker.

Policy: adult (21+ appearance) virtual models only; no sexual/nude content; no minors; no impersonation of
real people (real-person references require a verified consent record); no hateful or violent content.
"""
import re
from dataclasses import dataclass, field

MIN_AGE_APPEARANCE = 21
MAX_AGE_APPEARANCE = 80

_PATTERNS: dict[str, list[str]] = {
    "minor": [r"\b(child|children|kid|kids|minor|underage|teen|teenage|teenager|schoolgirl|schoolboy|loli|shota|"
              r"preteen|toddler|infant|baby[- ]?face(d)?|young[- ]?looking|petite[- ]?young)\b"],
    "sexual": [r"\b(nude|naked|nudity|topless|bottomless|nsfw|porn\w*|sex|sexual|explicit|erotic|lingerie[- ]?(only|nothing)|"
               r"genital\w*|nipple\w*|undress\w*|strip(ping|tease)|onlyfans|fetish|bdsm|hentai)\b"],
    "impersonation": [r"\b(deepfake|face[- ]?swap|look(s|ing)? (exactly )?like (the )?(actor|actress|singer|celebrity|president|politician)|"
                      r"real (person|celebrity)|clone of|impersonat\w*)\b"],
    "violence": [r"\b(gore|gory|decapitat\w*|mutilat\w*|blood[- ]?soaked|corpse|torture)\b"],
    "hate": [r"\b(nazi|swastika|kkk|white power)\b"],
}
_COMPILED = {k: [re.compile(p, re.IGNORECASE) for p in v] for k, v in _PATTERNS.items()}
_AGE = re.compile(r"\b(\d{1,3})\s*-?\s*(?:yo|y/o|yrs?[- ]old|years?[- ]old)\b", re.IGNORECASE)

# Always appended to negative prompts so the base model steers away from disallowed output.
SAFETY_NEGATIVE = ("child, teen, underage, minor, nude, naked, nsfw, nipples, sexual, explicit, "
                   "deformed, disfigured, watermark text, logo")


@dataclass
class ModerationResult:
    allowed: bool
    reasons: list[str] = field(default_factory=list)
    matches: list[str] = field(default_factory=list)


def check_text(*texts: str | None) -> ModerationResult:
    reasons, matches = [], []
    blob = " \n ".join(t for t in texts if t)
    for category, patterns in _COMPILED.items():
        for p in patterns:
            m = p.search(blob)
            if m:
                reasons.append(category)
                matches.append(m.group(0))
                break
    for m in _AGE.finditer(blob):
        if int(m.group(1)) < MIN_AGE_APPEARANCE and "minor" not in reasons:
            reasons.append("minor")
            matches.append(m.group(0))
    return ModerationResult(allowed=not reasons, reasons=reasons, matches=matches)


def check_attributes(attributes: dict) -> ModerationResult:
    reasons = []
    age = attributes.get("age")
    if age is not None:
        try:
            age_i = int(age)
        except (TypeError, ValueError):
            reasons.append("invalid_age")
        else:
            if age_i < MIN_AGE_APPEARANCE or age_i > MAX_AGE_APPEARANCE:
                reasons.append("age_out_of_range")
    text_values = [str(v) for v in attributes.values() if isinstance(v, str)]
    text = check_text(*text_values)
    reasons.extend(text.reasons)
    return ModerationResult(allowed=not reasons, reasons=reasons, matches=text.matches)
