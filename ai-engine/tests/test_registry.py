import pytest
from conftest import mark_installed

from ims_ai.errors import EngineUnavailable, LicenseError
from ims_ai.registry import Registry


def test_registry_loads_all_entries_with_required_fields():
    reg = Registry()
    assert len(reg.entries) >= 15
    for e in reg.entries:
        assert e.commercial_use in {"allowed", "restricted", "prohibited", "review_required"}, e.name
        assert e.license, e.name
        assert isinstance(e.hardware, dict)



def restricted_entry():
    """Synthetic entry with a restricted licence (none ship in the default registry)."""
    from ims_ai.registry import ModelEntry

    return ModelEntry(name="restricted-test", task="restricted_task", source="org/model", license="test-restricted",
                      commercial_use="restricted", approved=False)


@pytest.mark.parametrize("name", ["insightface-antelopev2", "idm-vton", "ootdiffusion", "catvton",
                                  "controlnet-openpose-sdxl-thibaud", "openpose-annotators-cmu"])
def test_non_commercial_models_are_never_deployable(name):
    e = Registry().by_name(name)
    ok, why = e.deployable(ack_restricted=True)
    assert not ok and "prohibits commercial use" in why


def test_review_required_and_restricted_gating(monkeypatch):
    reg = Registry()
    from ims_ai.registry import ModelEntry

    unreviewed = ModelEntry(name="u", task="t", source="o/m", license="x", commercial_use="review_required",
                            approved=True)
    assert not unreviewed.deployable(True)[0]
    assert reg.by_name("controlnet-openpose-sdxl").deployable(True)[0]  # xinsir, Apache-2.0
    r = restricted_entry()
    assert not r.deployable(False)[0]
    r.approved = True
    assert not r.deployable(False)[0]  # restricted still needs an explicit ack
    assert r.deployable(True)[0]


def test_resolve_requires_installation():
    reg = Registry()
    with pytest.raises(EngineUnavailable, match="not installed"):
        reg.resolve("base")
    mark_installed(reg.by_name("sdxl-base"))
    assert reg.resolve("base").name == "sdxl-base"


def test_resolve_prohibited_task_raises_license_error():
    with pytest.raises(LicenseError):
        Registry().resolve("face_embedding")


def test_ack_restricted_via_env(monkeypatch, tmp_path):
    reg_file = tmp_path / "reg.yaml"
    reg_file.write_text(
        "models:\n  - name: restricted-test\n    task: restricted_task\n    source: org/model\n"
        "    license: test-restricted\n    commercial_use: restricted\n    approved: true\n",
        encoding="utf-8")
    reg = Registry(reg_file)
    mark_installed(reg.by_name("restricted-test"))
    with pytest.raises((EngineUnavailable, LicenseError)):
        reg.resolve("restricted_task")  # no acknowledgement yet
    monkeypatch.setenv("IMS_ACK_RESTRICTED", "restricted-test")
    assert Registry(reg_file).resolve("restricted_task").name == "restricted-test"


def test_summary_reports_reasons():
    rows = {r["name"]: r for r in Registry().summary()}
    assert rows["sdxl-base"]["deployable"] is True and rows["sdxl-base"]["installed"] is False
    assert rows["insightface-antelopev2"]["deployable"] is False
    assert "commercial" in rows["insightface-antelopev2"]["reason"]
