from typing import Any, Dict
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import Setting
from ..security import get_current_user, require_role
from ..services.audit import log_audit

router = APIRouter(prefix="/api/settings", tags=["Settings"])


@router.get("", dependencies=[Depends(get_current_user)])
async def get_all_settings(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Setting))).scalars().all()
    return {r.key: r.value for r in rows}


@router.put("")
async def update_settings(
    payload: Dict[str, Any],
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    changed = []
    for k, v in payload.items():
        val_str = str(v)
        existing = await db.get(Setting, k)
        if existing:
            existing.value = val_str
        else:
            db.add(Setting(key=k, value=val_str))
        changed.append(f"{k}={val_str}")
    await log_audit(db, current_user, "UPDATE_SETTINGS", "settings", "global", ", ".join(changed[:8]))
    await db.commit()
    rows = (await db.execute(select(Setting))).scalars().all()
    return {"ok": True, "settings": {r.key: r.value for r in rows}}
