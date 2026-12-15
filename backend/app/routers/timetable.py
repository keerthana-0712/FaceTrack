import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import TimetableSlot
from ..security import get_current_user, require_role
from ..services.audit import log_audit

router = APIRouter(prefix="/api/timetable", tags=["Timetable"])


class TimetablePayload(BaseModel):
    cls: str
    subject: str
    teacher_username: Optional[str] = "teacher"
    day_of_week: int = -1  # -1=Daily, 0=Mon..6=Sun
    start_time: str
    end_time: str
    late_after_minutes: int = 15
    room: Optional[str] = ""


def _serialize(slot: TimetableSlot) -> dict:
    return {
        "id": slot.id,
        "cls": slot.cls,
        "subject": slot.subject,
        "teacher_username": slot.teacher_username,
        "day_of_week": slot.day_of_week,
        "start_time": slot.start_time,
        "end_time": slot.end_time,
        "late_after_minutes": slot.late_after_minutes,
        "room": slot.room or "",
    }


@router.get("", dependencies=[Depends(get_current_user)])
async def list_timetable(cls: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    q = select(TimetableSlot).order_by(TimetableSlot.cls, TimetableSlot.day_of_week, TimetableSlot.start_time)
    if cls:
        q = q.where(TimetableSlot.cls == cls)
    rows = (await db.execute(q)).scalars().all()
    return [_serialize(r) for r in rows]


@router.get("/active", dependencies=[Depends(get_current_user)])
async def get_active_slot(cls: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    now = datetime.datetime.now()
    dow = now.weekday()
    hm = now.strftime("%H:%M")
    q = select(TimetableSlot).where(TimetableSlot.day_of_week.in_([-1, dow]))
    if cls:
        q = q.where(TimetableSlot.cls == cls)
    slots = (await db.execute(q)).scalars().all()
    for s in slots:
        if s.start_time <= hm <= s.end_time:
            return {"active": _serialize(s)}
    return {"active": None}


@router.post("")
async def create_slot(
    payload: TimetablePayload,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    slot = TimetableSlot(
        cls=payload.cls.strip().upper(),
        subject=payload.subject.strip(),
        teacher_username=payload.teacher_username or current_user["username"],
        day_of_week=payload.day_of_week,
        start_time=payload.start_time,
        end_time=payload.end_time,
        late_after_minutes=payload.late_after_minutes,
        room=payload.room or "",
    )
    db.add(slot)
    await db.flush()
    await log_audit(db, current_user, "CREATE_TIMETABLE", "timetable", str(slot.id), f"{slot.cls} - {slot.subject} ({slot.start_time}-{slot.end_time})")
    await db.commit()
    return {"ok": True, "slot": _serialize(slot)}


@router.delete("/{slot_id}")
async def delete_slot(
    slot_id: int,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    slot = await db.get(TimetableSlot, slot_id)
    if not slot:
        raise HTTPException(status_code=404, detail="Timetable slot not found")
    await db.delete(slot)
    await log_audit(db, current_user, "DELETE_TIMETABLE", "timetable", str(slot_id), f"Removed {slot.cls} {slot.subject}")
    await db.commit()
    return {"ok": True}
