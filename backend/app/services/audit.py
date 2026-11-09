from sqlalchemy.orm import Session

from app.models import AuditLog

SENSITIVE = {"password", "token", "secret", "authorization"}


def audit(db: Session, user_id, action: str, resource_type: str | None = None, resource_id=None,
          ip: str | None = None, meta: dict | None = None):
    clean = {k: v for k, v in (meta or {}).items() if k.lower() not in SENSITIVE}
    db.add(AuditLog(user_id=user_id, action=action, resource_type=resource_type,
                    resource_id=str(resource_id) if resource_id else None, ip_address=ip, meta=clean or None))
