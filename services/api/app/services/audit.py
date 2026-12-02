import uuid

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.ratelimit import client_ip
from app.models import AuditLog


def audit(db: Session, actor_id: uuid.UUID | None, action: str, target=None, request: Request | None = None,
          **details) -> None:
    db.add(AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=type(target).__name__ if target is not None else None,
        target_id=str(getattr(target, "id", "")) or None if target is not None else None,
        ip_address=client_ip(request) if request else None,
        details={k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in details.items()},
    ))
