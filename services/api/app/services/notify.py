import uuid

from sqlalchemy.orm import Session

from app.models import Notification


def notify(db: Session, user_id: uuid.UUID, kind: str, title: str, body: str = "", link: str | None = None) -> None:
    db.add(Notification(user_id=user_id, kind=kind, title=title[:200], body=body[:2000], link=link))
