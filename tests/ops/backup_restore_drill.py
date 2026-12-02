"""Backup & recovery drill on real PostgreSQL (embedded via `pgserver`).

    .venv-backend/Scripts/python tests/ops/backup_restore_drill.py

1. fresh source DB -> `alembic upgrade head` + seed -> create real data through the API
2. run the production backup task (pg_dump -> gzip -> Fernet) -> encrypted object in storage
3. `python -m app.cli restore-backup <key> <target> --confirm` into an empty database
4. verify row counts for every table match, and encrypted columns still decrypt with the app key
Writes tests/ops/drill_results.json.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import uuid

import pgserver
import psycopg

ROOT = pathlib.Path(__file__).resolve().parents[2]
API_DIR = ROOT / "services" / "api"
PY = sys.executable


def main() -> int:
    srv = pgserver.get_server(os.path.join(tempfile.gettempdir(), "ims-pg"), cleanup_mode=None)
    admin = srv.get_uri()
    pg_bin = pathlib.Path(pgserver.__file__).parent / "pginstall" / "bin"
    src, dst = f"drill_src_{uuid.uuid4().hex[:6]}", f"drill_dst_{uuid.uuid4().hex[:6]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{src}"')
        c.execute(f'CREATE DATABASE "{dst}"')
    base = admin.rsplit("/", 1)[0].replace("postgresql://", "postgresql+psycopg://")
    tmp = tempfile.mkdtemp(prefix="ims-drill-")
    env = {**os.environ, "IMS_DATABASE_URL": f"{base}/{src}", "IMS_STORAGE_LOCAL_PATH": os.path.join(tmp, "storage"),
           "IMS_SECRET_KEY": "drill-secret-key-0123456789abcdef", "IMS_REDIS_URL": "", "IMS_ENVIRONMENT": "development",
           "PATH": str(pg_bin) + os.pathsep + os.environ["PATH"], "PYTHONPATH": str(API_DIR)}
    run = lambda *a, **kw: subprocess.run([PY, *a], cwd=API_DIR, env={**env, **kw.pop("env", {})}, check=True,  # noqa: E731
                                          capture_output=True, text=True, **kw)
    report = {"ok": False}
    try:
        run("-m", "alembic", "upgrade", "head")
        populate = r'''
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as c:
    r = c.post("/api/v1/auth/register", json={"email": "drill@example.com", "password": "DrillPassw0rd", "accept_terms": True})
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    for i in range(3):
        c.post("/api/v1/projects", json={"name": f"Project {i}"}, headers=h)
    import io
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (32, 32)).save(b, "PNG")
    r = c.post("/api/v1/identity/consents", headers=h, files={"document": ("d.png", b.getvalue(), "image/png")},
               data={"subject_name": "Encrypted Person", "subject_is_adult": "true", "scope": "catalogue usage rights"})
    assert r.status_code == 201, r.text
from app.core.db import SessionLocal
from app.models import BackupRecord
from app.tasks import run_backup
with SessionLocal() as db:
    b = BackupRecord(kind="database", status="requested"); db.add(b); db.commit(); bid = str(b.id)
status = run_backup(bid)
import json
with SessionLocal() as db:
    b = db.get(BackupRecord, __import__("uuid").UUID(bid))
    print("RESULT " + json.dumps({"status": status, "key": b.location, "size": b.size_bytes, "notes": b.notes}))
'''
        out = run("-c", populate).stdout
        res = json.loads(next(line for line in out.splitlines() if line.startswith("RESULT "))[7:])
        status, key = res["status"], res["key"]
        report.update(backup_status=status, backup_key=key, backup_bytes=res["size"], backup_notes=res["notes"])
        assert status == "completed", res
        raw = pathlib.Path(env["IMS_STORAGE_LOCAL_PATH"], key).read_bytes()
        report["encrypted_at_rest"] = not raw.startswith(b"PGDMP") and not raw.startswith(b"\x1f\x8b")
        assert report["encrypted_at_rest"]

        r = run("-m", "app.cli", "restore-backup", key, f"{base}/{dst}", "--confirm")
        report["restore_output"] = r.stdout.strip()

        counts = {}
        for db in (src, dst):
            with psycopg.connect(admin.rsplit("/", 1)[0] + f"/{db}") as c:
                tables = [t for (t,) in c.execute("select tablename from pg_tables where schemaname='public'")]
                counts[db] = {t: c.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tables}
        report["tables"] = len(counts[src])
        report["rows_source"] = sum(counts[src].values())
        report["rows_restored"] = sum(counts[dst].values())
        report["mismatched_tables"] = [t for t in counts[src] if counts[src][t] != counts[dst].get(t)]
        assert not report["mismatched_tables"], report["mismatched_tables"]

        check = r'''
from app.core.db import SessionLocal
from app.models import ConsentRecord, Project
with SessionLocal() as db:
    print(db.query(ConsentRecord).one().subject_name, db.query(Project).count())
'''
        report["restored_decrypts"] = run("-c", check, env={"IMS_DATABASE_URL": f"{base}/{dst}"}).stdout.strip()
        assert report["restored_decrypts"] == "Encrypted Person 3"
        report["ok"] = True
    except Exception as e:  # noqa: BLE001
        report["error"] = repr(e)[:2000]
        if isinstance(e, subprocess.CalledProcessError):
            report["stderr"] = (e.stderr or "")[-2000:]
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            for db in (src, dst):
                c.execute(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
        (ROOT / "tests" / "ops" / "drill_results.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
