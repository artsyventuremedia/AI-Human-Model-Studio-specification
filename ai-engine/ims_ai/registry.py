"""Model registry: licence gating + install location of every weight the engine may load."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from ims_ai.errors import EngineUnavailable, LicenseError

DEFAULT_REGISTRY = Path(__file__).resolve().parent.parent / "model-registry" / "models.yaml"
INSTALL_MARKER = ".ims_installed.json"
DEPLOYABLE = {"allowed", "restricted"}


def models_dir() -> Path:
    return Path(os.environ.get("IMS_MODELS_DIR", Path.home() / ".ims" / "models"))


@dataclass
class ModelEntry:
    name: str
    task: str
    source: str | None
    version: str = "1"
    revision: str | None = None
    architecture: str = ""
    license: str = ""
    license_url: str | None = None
    commercial_use: str = "review_required"
    approved: bool = False
    reviewed_by: str | None = None
    notes: str = ""
    supported_tasks: list[str] = field(default_factory=list)
    hardware: dict = field(default_factory=dict)
    checksum_sha256: str | None = None
    install_config: dict = field(default_factory=dict)

    @property
    def safe_name(self) -> str:
        return re.sub(r"[^a-zA-Z0-9_.-]", "_", self.name)

    @property
    def path(self) -> Path:
        # `path_alias` lets several registry entries share one download (e.g. IP-Adapter weights + image encoder).
        alias = self.install_config.get("path_alias")
        return models_dir() / (re.sub(r"[^a-zA-Z0-9_.-]", "_", alias) if alias else self.safe_name)

    @property
    def installed(self) -> bool:
        return (self.path / INSTALL_MARKER).exists()

    def install_record(self) -> dict:
        try:
            return json.loads((self.path / INSTALL_MARKER).read_text())
        except (OSError, ValueError):
            return {}

    def deployable(self, ack_restricted: bool = False) -> tuple[bool, str]:
        if self.commercial_use == "prohibited":
            return False, f"{self.name}: licence '{self.license}' prohibits commercial use"
        if self.commercial_use not in DEPLOYABLE:
            return False, f"{self.name}: licence status '{self.commercial_use}' - legal review required"
        if not self.approved:
            return False, f"{self.name}: not approved in the model registry"
        if self.commercial_use == "restricted" and not ack_restricted:
            return False, f"{self.name}: restricted licence ('{self.license}') requires explicit acknowledgement"
        return True, "ok"


class Registry:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.environ.get("IMS_REGISTRY_FILE", DEFAULT_REGISTRY))
        data = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        self.entries = [ModelEntry(**m) for m in data.get("models", [])]
        # Restricted licences acknowledged by the operator (comma-separated names).
        self.acked = {s.strip() for s in os.environ.get("IMS_ACK_RESTRICTED", "").split(",") if s.strip()}

    def by_name(self, name: str) -> ModelEntry:
        for e in self.entries:
            if e.name == name:
                return e
        raise KeyError(name)

    def for_task(self, task: str) -> list[ModelEntry]:
        return [e for e in self.entries if e.task == task]

    def resolve(self, task: str) -> ModelEntry:
        """Return the deployable + installed entry for a task, or raise EngineUnavailable explaining why."""
        candidates = self.for_task(task)
        if not candidates:
            raise EngineUnavailable(f"No model registered for task '{task}'")
        reasons = []
        for e in candidates:
            ok, why = e.deployable(ack_restricted=e.name in self.acked)
            if not ok:
                reasons.append(why)
                continue
            if not e.installed:
                reasons.append(f"{e.name}: weights not installed (run scripts/install_models.py {e.name})")
                continue
            return e
        exc = LicenseError if all("licence" in r or "approved" in r or "review" in r for r in reasons) else EngineUnavailable
        raise exc(f"Task '{task}' unavailable: " + "; ".join(reasons))

    def available(self, task: str) -> bool:
        try:
            self.resolve(task)
            return True
        except EngineUnavailable:
            return False

    def summary(self) -> list[dict]:
        out = []
        for e in self.entries:
            ok, why = e.deployable(ack_restricted=e.name in self.acked)
            out.append({"name": e.name, "task": e.task, "version": e.version, "license": e.license,
                        "commercial_use": e.commercial_use, "approved": e.approved, "deployable": ok,
                        "reason": None if ok else why, "installed": e.installed,
                        "checksum_sha256": e.install_record().get("checksum_sha256") or e.checksum_sha256})
        return out


@lru_cache
def get_registry() -> Registry:
    return Registry()
