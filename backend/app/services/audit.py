import datetime
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AuditLog


async def log_audit(
    db: AsyncSession,
    user: Optional[dict],
    action: str,
    entity_type: str,
    entity_id: str = "",
    details: str = "",
) -> None:
    actor = (user or {}).get("username", "system")
    role = (user or {}).get("role", "system")
    db.add(AuditLog(
        actor_username=actor,
        actor_role=role,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id or ""),
        details=details,
        created_at=datetime.datetime.utcnow().isoformat(),
    ))
