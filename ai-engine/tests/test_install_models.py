import json
import sys
import types

import install_models
import pytest

from ims_ai.registry import INSTALL_MARKER, Registry


def test_cli_refuses_prohibited_model(capsys):
    rc = install_models.main(["insightface-antelopev2"])
    assert rc == 2
    assert "[refused]" in capsys.readouterr().out


def test_cli_refuses_unreviewed_model(capsys, tmp_path):
    # Synthetic registry (no shipped entry is review_required any more) - the CLI must refuse before any download.
    reg = tmp_path / "reg.yaml"
    reg.write_text(
        "models:\n"
        "  - name: unreviewed-test\n    task: t\n    source: org/model\n    license: x\n"
        "    commercial_use: review_required\n    approved: false\n",
        encoding="utf-8")
    assert install_models.main(["--registry", str(reg), "unreviewed-test"]) == 2
    assert "review" in capsys.readouterr().out


def test_restricted_requires_ack():
    from ims_ai.registry import ModelEntry

    e = ModelEntry(name="restricted-test", task="restricted_task", source="org/model", license="test-restricted",
                   commercial_use="restricted", approved=True)
    with pytest.raises(install_models.InstallRefused, match="acknowledgement"):
        install_models.check_allowed(e, ack_restricted=False)
    install_models.check_allowed(e, ack_restricted=True)


def test_pickle_patterns_refused():
    e = Registry().by_name("sd15-dev")
    e.install_config = {"allow_patterns": ["unet/diffusion_pytorch_model.bin"]}
    with pytest.raises(install_models.InstallRefused, match="pickle"):
        install_models.check_allowed(e, False)


def _fake_hub(monkeypatch, payload: bytes):
    calls = {}

    def snapshot_download(repo_id, revision, local_dir, allow_patterns, ignore_patterns, token):
        calls.update(repo_id=repo_id, allow=allow_patterns, ignore=ignore_patterns)
        from pathlib import Path

        p = Path(local_dir) / "unet"
        p.mkdir(parents=True, exist_ok=True)
        (p / "diffusion_pytorch_model.safetensors").write_bytes(payload)

    monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(snapshot_download=snapshot_download))
    return calls


def test_install_records_checksum_and_blocks_pickles(monkeypatch):
    calls = _fake_hub(monkeypatch, b"weights-v1")
    e = Registry().by_name("sd15-dev")
    e.checksum_sha256 = None  # exercise the unpinned path (the real entry is pinned to the verified weights)
    rec = install_models.install(e)
    assert calls["repo_id"] == "stable-diffusion-v1-5/stable-diffusion-v1-5"
    assert "*.bin" in calls["ignore"] and "*.ckpt" in calls["ignore"]
    marker = json.loads((e.path / INSTALL_MARKER).read_text())
    assert marker["checksum_sha256"] == rec["checksum_sha256"] and len(rec["checksum_sha256"]) == 64
    assert e.installed


def test_install_checksum_mismatch_not_marked_installed(monkeypatch):
    _fake_hub(monkeypatch, b"tampered")
    e = Registry().by_name("sd15-dev")
    e.checksum_sha256 = "0" * 64
    with pytest.raises(install_models.InstallRefused, match="checksum mismatch"):
        install_models.install(e)
    assert not e.installed


def test_tree_digest_is_stable(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.safetensors").write_bytes(b"1")
    (tmp_path / "b.safetensors").write_bytes(b"2")
    d1 = install_models.tree_digest(tmp_path)
    assert d1 == install_models.tree_digest(tmp_path)
    (tmp_path / "b.safetensors").write_bytes(b"3")
    assert install_models.tree_digest(tmp_path) != d1


def test_install_refuses_when_no_weight_files_arrive(monkeypatch):
    """Regression: a pattern/variant mismatch used to download only configs yet mark the model installed."""

    def snapshot_download(repo_id, revision, local_dir, allow_patterns, ignore_patterns, token):
        from pathlib import Path

        Path(local_dir, "unet").mkdir(parents=True, exist_ok=True)
        Path(local_dir, "unet", "config.json").write_text("{}")

    monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(snapshot_download=snapshot_download))
    e = Registry().by_name("sd15-dev")
    with pytest.raises(install_models.InstallRefused, match="no weight files"):
        install_models.install(e)
    assert not e.installed
