"""Engine facade: wires runtime + registry + modules and reports which job types this host can actually run."""
from __future__ import annotations

import logging

from ims_ai.editing import Editor
from ims_ai.errors import EngineUnavailable
from ims_ai.face import FaceDetector, FaceRefiner
from ims_ai.generation import ImageGenerator
from ims_ai.identity import IdentityEngine
from ims_ai.pose import PoseControl
from ims_ai.quality import IdentityScorer
from ims_ai.registry import Registry, get_registry
from ims_ai.restore import Restorer
from ims_ai.runtime import Runtime, get_runtime
from ims_ai.safety import SafetyChecker
from ims_ai.segmentation import Segmenter
from ims_ai.training import LoraTrainer
from ims_ai.tryon import TryOnEngine
from ims_ai.upscale import Upscaler

log = logging.getLogger("ims_ai.engine")

POOL_JOB_TYPES = {
    "image": ["txt2img", "img2img", "variation", "identity", "photoshoot", "tryon", "color_variation"],
    "edit": ["inpaint", "outpaint", "replace_background", "remove_object", "face_refine", "restore", "upscale", "relight"],
    "cpu": ["remove_background", "product_cutout"],
    "training": ["lora_training"],
}
# Registry tasks each job type needs. A tuple inside the list means "any one of".
REQUIREMENTS: dict[str, list] = {
    "txt2img": [("base", "base_dev")], "img2img": [("base", "base_dev")], "variation": [("base", "base_dev")],
    "relight": [("base", "base_dev")],
    # identity/photoshoot/tryon: IP-Adapters must match the base architecture (see PAIRED below).
    "identity": [], "photoshoot": [], "tryon": ["segmentation"], "color_variation": [("base", "base_dev"), "segmentation"],
    "inpaint": [("inpaint", "base", "base_dev")], "outpaint": [("inpaint", "base", "base_dev")],
    "remove_object": [("inpaint", "base", "base_dev")], "face_refine": [("inpaint", "base", "base_dev")],
    "restore": [("inpaint", "base", "base_dev")],
    "replace_background": [("inpaint", "base", "base_dev"), "segmentation"],
    "upscale": [("base", "base_dev")],
    "remove_background": ["segmentation"], "product_cutout": ["segmentation"],
    "lora_training": ["base"],
}
# Architecture-paired requirements: SDXL base + SDXL adapters, or the SD 1.5 dev base + SD 1.5 adapters.
PAIRED = {"identity": ["identity"], "photoshoot": ["identity"], "tryon": ["identity", "garment"]}
NEEDS_TORCH = set(REQUIREMENTS) - {"remove_background", "product_cutout"}
# Python packages a job type needs beyond torch/diffusers (reported as unavailable when missing).
PY_DEPS = {"face_refine": ["cv2"], "restore": ["cv2"], "identity": ["cv2"], "photoshoot": ["cv2"], "tryon": ["cv2"],
           "remove_background": ["rembg"], "product_cutout": ["rembg"], "replace_background": ["rembg"],
           "color_variation": ["rembg"], "lora_training": ["peft"]}


def _missing_modules(names: list[str]) -> list[str]:
    import importlib.util

    return [n for n in names if importlib.util.find_spec(n) is None]


class Engine:
    def __init__(self, runtime: Runtime | None = None, registry: Registry | None = None):
        self.rt = runtime or get_runtime()
        self.reg = registry or get_registry()
        self.generator = ImageGenerator(self.rt, self.reg)
        self.segmenter = Segmenter(self.reg)
        self.faces = FaceDetector()
        self.scorer = IdentityScorer(self.rt, self.reg, self.faces)
        self.pose = PoseControl(self.rt, self.reg)
        self.identity = IdentityEngine(self.rt, self.reg, self.generator, self.pose, self.scorer)
        self.editor = Editor(self.rt, self.reg, self.generator, self.segmenter)
        self.face_refiner = FaceRefiner(self.rt, self.editor, self.faces)
        self.upscaler = Upscaler(self.rt, self.reg)
        self.restorer = Restorer(self.face_refiner, self.upscaler)
        self.tryon = TryOnEngine(self.rt, self.reg, self.identity, self.editor, self.segmenter)
        self.trainer = LoraTrainer(self.rt, self.reg, self.generator)
        self.safety = SafetyChecker(self.rt, self.reg)

    # ------------------------------------------------------------------ capability discovery
    def _req_ok(self, req) -> tuple[bool, str]:
        options = req if isinstance(req, tuple) else (req,)
        reasons = []
        for task in options:
            try:
                self.reg.resolve(task)
                return True, ""
            except EngineUnavailable as e:
                reasons.append(e.reason)
        return False, " | ".join(reasons)

    def _paired_ok(self, kinds: list[str]) -> tuple[bool, str]:
        """True if SDXL base + all SDXL adapters, or SD 1.5 dev base + all dev adapters, are deployable+installed."""
        reasons = []
        for base, suffix in (("base", ""), ("base_dev", "_dev")):
            missing = []
            for task in [base] + [k + suffix for k in kinds]:
                try:
                    self.reg.resolve(task)
                except EngineUnavailable as e:
                    missing.append(e.reason)
            if not missing:
                return True, ""
            reasons.append(" & ".join(missing))
        return False, " | ".join(reasons)

    def job_type_status(self, job_type: str) -> tuple[bool, str]:
        if job_type in NEEDS_TORCH:
            ok, why = self.rt.status()
            if not ok:
                return False, why
        missing = _missing_modules(PY_DEPS.get(job_type, []))
        if missing:
            return False, f"missing Python package(s): {', '.join(missing)}"
        if job_type == "lora_training" and self.rt.device != "cuda":
            return False, "LoRA training requires a CUDA GPU"
        if job_type in PAIRED:
            ok, why = self._paired_ok(PAIRED[job_type])
            if not ok:
                return False, why
        for req in REQUIREMENTS[job_type]:
            ok, why = self._req_ok(req)
            if not ok:
                return False, why
        ok, why = self.safety.available()
        if not ok and self.safety.required:
            return False, f"output safety classifier unavailable (fail-closed): {why}"
        return True, "ok"

    def capabilities(self, pools: list[str]) -> tuple[list[str], dict[str, str]]:
        caps, missing = [], {}
        for pool in pools:
            for jt in POOL_JOB_TYPES.get(pool, []):
                ok, why = self.job_type_status(jt)
                (caps.append(jt) if ok else missing.__setitem__(jt, why))
        return caps, missing

    def status(self, pools: list[str]) -> tuple[str, str, list[str]]:
        caps, missing = self.capabilities(pools)
        if caps:
            detail = f"{self.rt.status()[1]}; {len(caps)} job types available"
            if missing:
                detail += f"; unavailable: {', '.join(sorted(missing))}"
            return "online", detail[:500], caps
        reasons = sorted(set(missing.values()))
        return "unavailable", ("; ".join(reasons) or "no job types configured for these pools")[:500], []
