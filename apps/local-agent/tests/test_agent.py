import http.client
import json
import socket
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "apps" / "local-agent"), str(ROOT / "ai-engine"), str(ROOT / "workers" / "inference")]

from ims_local_agent import cli  # noqa: E402
from ims_local_agent import config as cfg  # noqa: E402
from ims_local_agent.status_server import DEFAULT_PORT, start, status_port  # noqa: E402

CRED_VARS = ("IMS_API_URL", "IMS_DEVICE_ID", "IMS_DEVICE_SECRET")


def test_config_roundtrip_protects_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("IMS_AGENT_CONFIG", str(tmp_path / "agent.json"))
    for v in CRED_VARS:
        monkeypatch.delenv(v, raising=False)
    p = cfg.save(cfg.AgentConfig(api_url="https://studio.test", device_id="dev1", device_secret="super-secret-123"))
    raw = p.read_text()
    if sys.platform == "win32":
        assert "super-secret-123" not in raw and '"dpapi:' in raw
    loaded = cfg.load()
    assert loaded.device_secret == "super-secret-123"
    assert loaded.worker_api == "https://studio.test/api/v1/workers"


def test_env_credentials_without_config_file(tmp_path, monkeypatch):
    monkeypatch.setenv("IMS_AGENT_CONFIG", str(tmp_path / "none.json"))
    monkeypatch.setenv("IMS_API_URL", "https://studio.test")
    monkeypatch.setenv("IMS_DEVICE_ID", "d9")
    monkeypatch.setenv("IMS_DEVICE_SECRET", "s9")
    c = cfg.load()
    assert (c.device_id, c.device_secret) == ("d9", "s9")


def test_unpaired_agent_exits(tmp_path, monkeypatch):
    monkeypatch.setenv("IMS_AGENT_CONFIG", str(tmp_path / "missing.json"))
    for v in CRED_VARS:
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(SystemExit, match="not paired"):
        cfg.load()


def test_pair_reads_env_not_args(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("IMS_AGENT_CONFIG", str(tmp_path / "agent.json"))
    monkeypatch.delenv("IMS_DEVICE_ID", raising=False)
    monkeypatch.delenv("IMS_DEVICE_SECRET", raising=False)
    assert cli.main(["pair", "--api-url", "https://x"]) == 2
    assert json.loads(capsys.readouterr().out)["ok"] is False
    with pytest.raises(SystemExit):  # there is no --secret flag
        cli.main(["pair", "--api-url", "https://x", "--secret", "leak"])


def test_cli_list_and_install_emit_pure_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("IMS_MODELS_DIR", str(tmp_path / "m"))
    from ims_ai.registry import get_registry

    get_registry.cache_clear()
    assert cli.main(["list"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert any(r["name"] == "sdxl-base" for r in rows)
    assert cli.main(["install", "insightface-antelopev2"]) == 2
    res = json.loads(capsys.readouterr().out)["results"][0]
    assert res["ok"] is False and res["refused"] is True
    assert cli.main(["remove", "sdxl-base"]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "not installed"


def test_default_status_port(monkeypatch):
    monkeypatch.delenv("IMS_AGENT_STATUS_PORT", raising=False)
    assert status_port() == DEFAULT_PORT == 8765
    monkeypatch.setenv("IMS_AGENT_STATUS_PORT", "9999")
    assert status_port() == 9999


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _req(port, path, method="GET", headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(method, path, headers=headers or {})
    r = c.getresponse()
    return r.status, json.loads(r.read() or b"{}"), dict(r.getheaders())


def test_status_server_contract_security_and_shutdown():
    port = _free_port()
    stopped = threading.Event()
    srv = start(port, lambda: {"worker_id": "device-1", "status": "unavailable", "status_detail": "No usable GPU"},
                lambda: [{"name": "sdxl-base"}], stopped.set)
    try:
        code, body, _ = _req(port, "/status")
        assert code == 200 and body == {"running": True, "worker_id": "device-1", "status": "unavailable",
                                        "status_detail": "No usable GPU"}
        assert _req(port, "/models")[1]["models"][0]["name"] == "sdxl-base"
        assert _req(port, "/status", headers={"Host": "evil.example.com"})[0] == 403  # DNS rebinding
        assert _req(port, "/status", headers={"Origin": "https://evil.example.com"})[0] == 403
        assert _req(port, "/shutdown", "POST", {"Origin": "https://evil.example.com"})[0] == 403
        assert not stopped.is_set()
        code, _, hdrs = _req(port, "/status", headers={"Origin": "tauri://localhost"})
        assert code == 200 and hdrs.get("Access-Control-Allow-Origin") == "tauri://localhost"
        assert _req(port, "/shutdown", "POST")[0] == 202
        assert stopped.wait(2)
        assert srv.server_address[0] == "127.0.0.1"
    finally:
        srv.shutdown()
