"""Device credential storage.

Windows: %APPDATA%\\AIHumanModelStudio\\agent.json with the device secret encrypted by DPAPI (CryptProtectData,
bound to the current Windows user). Other OSes: ~/.config/ims/agent.json with mode 0600.
Environment variables IMS_API_URL / IMS_DEVICE_ID / IMS_DEVICE_SECRET override the file (CI / services)."""
from __future__ import annotations

import base64
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


def config_path() -> Path:
    if os.environ.get("IMS_AGENT_CONFIG"):
        return Path(os.environ["IMS_AGENT_CONFIG"])
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "AIHumanModelStudio" / "agent.json"
    return Path.home() / ".config" / "ims" / "agent.json"


# ---------------------------------------------------------------- DPAPI (Windows)
def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    inp = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    entropy_bytes = b"ims-local-agent"
    ebuf = ctypes.create_string_buffer(entropy_bytes, len(entropy_bytes))
    entropy = BLOB(len(entropy_bytes), ctypes.cast(ebuf, ctypes.POINTER(ctypes.c_char)))
    CRYPTPROTECT_UI_FORBIDDEN = 0x1
    if protect:
        ok = crypt32.CryptProtectData(ctypes.byref(inp), ctypes.c_wchar_p("ims-device-secret"), ctypes.byref(entropy),
                                      None, None, CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(inp), None, ctypes.byref(entropy), None, None,
                                        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    if not ok:
        raise OSError(f"DPAPI {'protect' if protect else 'unprotect'} failed: {ctypes.GetLastError()}")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def protect(secret: str) -> str:
    if sys.platform == "win32":
        return "dpapi:" + base64.b64encode(_dpapi(secret.encode(), True)).decode()
    return "plain:" + secret  # protected by 0600 file permissions


def unprotect(value: str) -> str:
    scheme, _, payload = value.partition(":")
    if scheme == "dpapi":
        return _dpapi(base64.b64decode(payload), False).decode()
    if scheme == "plain":
        return payload
    raise ValueError("unknown secret encoding")


@dataclass
class AgentConfig:
    api_url: str
    device_id: str
    device_secret: str
    pools: str = "image,edit,cpu"
    status_port: int = 8765

    @property
    def worker_api(self) -> str:
        base = self.api_url.rstrip("/")
        return base if base.endswith("/workers") else f"{base}/api/v1/workers"


def save(cfg: AgentConfig) -> Path:
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(cfg)
    data["device_secret"] = protect(cfg.device_secret)
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    if sys.platform != "win32":
        os.chmod(p, 0o600)
    return p


def load() -> AgentConfig:
    data: dict = {}
    p = config_path()
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        data["device_secret"] = unprotect(data["device_secret"])
    for env, key in (("IMS_API_URL", "api_url"), ("IMS_DEVICE_ID", "device_id"), ("IMS_DEVICE_SECRET", "device_secret")):
        if os.environ.get(env):
            data[key] = os.environ[env]
    missing = [k for k in ("api_url", "device_id", "device_secret") if not data.get(k)]
    if missing:
        raise SystemExit(f"Agent not paired (missing {', '.join(missing)}). Run: ims-agent pair --api-url ... "
                         "--device-id ... --secret ...  (values come from POST /api/v1/devices)")
    return AgentConfig(**{k: v for k, v in data.items() if k in AgentConfig.__dataclass_fields__})
