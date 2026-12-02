"""Celery background tasks (CPU side). GPU inference is NOT run through Celery — see ADR-003.

Run:  celery -A app.tasks.celery_app worker -l info      and      celery -A app.tasks.celery_app beat -l info
"""
import gzip
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.security import _fernet
from app.core.storage import get_storage
from app.models import (
    BackupRecord,
    BillingTransaction,
    GeneratedImage,
    Organization,
    StorageRecord,
    Subscription,
    UserSession,
)
from app.services import jobs as jobsvc

log = logging.getLogger("ims.tasks")

try:
    from celery import Celery
    from celery.schedules import crontab

    celery_app = Celery("ims", broker=get_settings().celery_broker_url or get_settings().redis_url or "redis://localhost:6379/0")
    celery_app.conf.update(task_acks_late=True, worker_prefetch_multiplier=1, timezone="UTC",
                           task_default_queue="default")  # must match the worker -Q list (compose/k8s)
    celery_app.conf.beat_schedule = {
        "requeue-stale-jobs": {"task": "app.tasks.requeue_stale_jobs", "schedule": 60.0},
        "purge-deleted-assets": {"task": "app.tasks.purge_deleted_assets", "schedule": crontab(minute=15, hour=3)},
        "expire-sessions": {"task": "app.tasks.expire_sessions", "schedule": crontab(minute=30, hour=3)},
        "renew-subscriptions": {"task": "app.tasks.renew_subscriptions", "schedule": crontab(minute=0, hour=1)},
        "nightly-backup": {"task": "app.tasks.scheduled_backup", "schedule": crontab(minute=0, hour=2)},
        "auto-train-identities": {"task": "app.tasks.auto_train_identities", "schedule": crontab(minute=20)},
    }
    task = celery_app.task
except ImportError:  # pragma: no cover - celery optional in dev/test
    celery_app = None

    def task(fn=None, **_):
        return fn if fn else (lambda f: f)


DEFAULT_RETENTION_DAYS = 30


@task(name="app.tasks.requeue_stale_jobs")
def requeue_stale_jobs() -> int:
    with SessionLocal() as db:
        n = jobsvc.requeue_stale(db)
        db.commit()
        return n


@task(name="app.tasks.purge_deleted_assets")
def purge_deleted_assets() -> int:
    """Retention control: permanently delete soft-deleted assets older than the org's retention period."""
    storage, purged = get_storage(), 0
    with SessionLocal() as db:
        orgs = {o.id: o for o in db.scalars(select(Organization)).all()}
        rows = db.scalars(select(GeneratedImage).where(GeneratedImage.is_deleted.is_(True))).all()
        now = datetime.now(UTC)
        for img in rows:
            days = (orgs.get(img.org_id).policies if orgs.get(img.org_id) else {}).get("retention_days",
                                                                                       DEFAULT_RETENTION_DAYS)
            deleted_at = img.deleted_at or img.updated_at
            deleted_at = deleted_at if deleted_at.tzinfo else deleted_at.replace(tzinfo=UTC)
            if deleted_at > now - timedelta(days=days):
                continue
            for key in filter(None, [img.storage_key, img.thumbnail_key]):
                try:
                    storage.delete(key)
                except Exception:  # noqa: BLE001
                    log.warning("could not delete %s", key)
                rec = db.scalar(select(StorageRecord).where(StorageRecord.storage_key == key))
                if rec:
                    db.delete(rec)
            db.delete(img)
            purged += 1
        db.commit()
    return purged


@task(name="app.tasks.expire_sessions")
def expire_sessions() -> int:
    with SessionLocal() as db:
        rows = db.scalars(select(UserSession).where(UserSession.expires_at < datetime.now(UTC))).all()
        for s in rows:
            db.delete(s)
        db.commit()
        return len(rows)


@task(name="app.tasks.renew_subscriptions")
def renew_subscriptions() -> int:
    """Grant monthly credits at period rollover (annual plans still receive credits monthly)."""
    now, renewed = datetime.now(UTC), 0
    with SessionLocal() as db:
        for s in db.scalars(select(Subscription).where(Subscription.status == "active")).all():
            end = s.current_period_end
            if end is None:
                continue
            end = end if end.tzinfo else end.replace(tzinfo=UTC)
            if end > now or s.org_id is None:
                continue
            org = db.get(Organization, s.org_id)
            org.credit_balance += s.monthly_credits
            db.add(BillingTransaction(org_id=org.id, kind="credit_grant", credits=s.monthly_credits,
                                      description=f"{s.plan.title()} monthly credits"))
            s.current_period_start, s.current_period_end = now, now + timedelta(days=30)
            renewed += 1
        db.commit()
    return renewed


def _pg_dump_url() -> str | None:
    url = get_settings().database_url
    return url.replace("+psycopg", "") if url.startswith("postgresql") else None


@task(name="app.tasks.run_backup")
def run_backup(backup_id: str) -> str:
    """Encrypted database backup (pg_dump -> gzip -> Fernet/AES) stored in object storage under backups/."""
    with SessionLocal() as db:
        b = db.get(BackupRecord, uuid.UUID(backup_id))
        if b is None:
            return "missing"
        b.status = "running"
        db.commit()
        try:
            url = _pg_dump_url()
            if b.kind in ("database", "full"):
                if not url or not shutil.which("pg_dump"):
                    raise RuntimeError("pg_dump not available or database is not PostgreSQL; use scripts/backup.sh")
                with tempfile.TemporaryDirectory() as tmp:
                    dump = os.path.join(tmp, "db.dump")
                    subprocess.run(["pg_dump", "--format=custom", f"--file={dump}", url], check=True, timeout=3600)
                    with open(dump, "rb") as f:
                        payload = _fernet().encrypt(gzip.compress(f.read()))
                key = f"backups/{datetime.now(UTC):%Y%m%d-%H%M%S}-{b.id.hex[:8]}.dump.gz.enc"
                get_storage().put(key, payload, "application/octet-stream")
                b.location, b.size_bytes = key, len(payload)
            if b.kind == "storage":
                b.notes = (b.notes + " | object storage is replicated via scripts/backup.sh (mc mirror)").strip(" |")
            b.status = "completed"
        except Exception as e:  # noqa: BLE001
            b.status, b.notes = "failed", f"{b.notes} | {e}"[:2000]
        db.commit()
        return b.status


@task(name="app.tasks.scheduled_backup")
def scheduled_backup() -> str:
    with SessionLocal() as db:
        b = BackupRecord(kind="database", status="requested", notes="nightly")
        db.add(b)
        db.commit()
        bid = str(b.id)
    return run_backup(bid)


def enqueue_backup(backup_id: str) -> None:
    if celery_app is not None and get_settings().environment == "production":
        run_backup.delay(backup_id)
    else:  # dev/test: run in a background thread so the request returns immediately
        threading.Thread(target=run_backup, args=(backup_id,), daemon=True).start()


@task(name="app.tasks.auto_train_identities")
def auto_train_identities() -> dict:
    """Hourly: let every eligible model train (or retrain) itself."""
    from app.services import autotrain

    with SessionLocal() as db:
        out = autotrain.sweep(db)
        db.commit()
        return out
