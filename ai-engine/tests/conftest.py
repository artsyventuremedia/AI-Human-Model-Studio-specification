import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


@pytest.fixture(autouse=True)
def isolated_models_dir(tmp_path, monkeypatch):
    """Every test gets an empty models dir, no CPU permission, no acked restricted licences."""
    monkeypatch.setenv("IMS_MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.delenv("IMS_ALLOW_CPU", raising=False)
    monkeypatch.delenv("IMS_ACK_RESTRICTED", raising=False)
    monkeypatch.delenv("IMS_BASE_MODEL", raising=False)
    from ims_ai import registry, runtime

    registry.get_registry.cache_clear()
    runtime._runtime = None
    yield tmp_path / "models"


def mark_installed(entry):
    import json

    entry.path.mkdir(parents=True, exist_ok=True)
    (entry.path / ".ims_installed.json").write_text(json.dumps({"name": entry.name, "checksum_sha256": "x"}))
