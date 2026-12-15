import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import AttendanceRecord, LeaveRequest, Student
from ..security import get_current_user, require_role
from ..services.audit import log_audit

router = APIRouter(prefix="/api/leaves", tags=["Leave & OD"])


class LeaveCreatePayload(BaseModel):
    student_id: Optional[str] = None
    leave_type: str = "medical"  # medical | od | personal
    start_date: str
    end_date: str
    reason: str


class LeaveReviewPayload(BaseModel):
    action: str  # approve | reject
    review_note: Optional[str] = ""


def _serialize_leave(lr: LeaveRequest) -> dict:
    return {
        "id": lr.id,
        "student_id": lr.student_id,
        "student_name": lr.student_name,
        "cls": lr.cls,
        "leave_type": lr.leave_type,
        "start_date": lr.start_date,
        "end_date": lr.end_date,
        "reason": lr.reason,
        "status": lr.status,
        "submitted_by": lr.submitted_by,
        "reviewed_by": lr.reviewed_by,
        "review_note": lr.review_note or "",
        "created_at": lr.created_at,
        "reviewed_at": lr.reviewed_at,
    }


@router.get("")
async def list_leaves(
    status: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(LeaveRequest).order_by(LeaveRequest.id.desc())
    if current_user.get("role") in ("student", "parent"):
        sid = current_user.get("student_id")
        if not sid:
            return []
        q = q.where(LeaveRequest.student_id == sid)
    if status and status != "all":
        q = q.where(LeaveRequest.status == status)
    rows = (await db.execute(q)).scalars().all()
    return [_serialize_leave(r) for r in rows]


@router.post("")
async def submit_leave(
    payload: LeaveCreatePayload,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    role = current_user.get("role")
    sid = current_user.get("student_id") if role in ("student", "parent") else (payload.student_id or "")
    if not sid:
        raise HTTPException(status_code=400, detail="student_id is required")

    student = await db.get(Student, sid)
    if not student:
        raise HTTPException(status_code=404, detail=f"Student '{sid}' not found")

    if payload.leave_type not in ("medical", "od", "personal"):
        raise HTTPException(status_code=400, detail="leave_type must be medical, od, or personal")

    try:
        d1 = datetime.datetime.strptime(payload.start_date, "%Y-%m-%d").date()
        d2 = datetime.datetime.strptime(payload.end_date, "%Y-%m-%d").date()
        if d2 < d1:
            raise HTTPException(status_code=400, detail="end_date cannot be before start_date")
    except ValueError:
        raise HTTPException(status_code=400, detail="Dates must be YYYY-MM-DD")

    lr = LeaveRequest(
        student_id=student.id,
        student_name=student.name,
        cls=student.cls or "General",
        leave_type=payload.leave_type,
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason.strip(),
        status="pending",
        submitted_by=current_user["username"],
        created_at=datetime.datetime.utcnow().isoformat(),
    )
    db.add(lr)
    await db.flush()
    await log_audit(db, current_user, "SUBMIT_LEAVE", "leave_request", str(lr.id), f"{student.id} requested {lr.leave_type} ({lr.start_date} to {lr.end_date})")
    await db.commit()
    return {"ok": True, "leave": _serialize_leave(lr)}


@router.post("/{leave_id}/review")
async def review_leave(
    leave_id: int,
    payload: LeaveReviewPayload,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    action = payload.action.strip().lower()
    if action not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="action must be approve or reject")

    lr = await db.get(LeaveRequest, leave_id)
    if not lr:
        raise HTTPException(status_code=404, detail="Leave request not found")

    lr.status = "approved" if action == "approve" else "rejected"
    lr.reviewed_by = current_user["username"]
    lr.review_note = payload.review_note or ""
    lr.reviewed_at = datetime.datetime.utcnow().isoformat()

    updated_days = 0
    if action == "approve":
        target_status = "od" if lr.leave_type == "od" else "excused"
        d1 = datetime.datetime.strptime(lr.start_date, "%Y-%m-%d").date()
        d2 = datetime.datetime.strptime(lr.end_date, "%Y-%m-%d").date()
        cur = d1
        while cur <= d2:
            ds = cur.strftime("%Y-%m-%d")
            existing = (
                await db.execute(
                    select(AttendanceRecord).where(
                        and_(AttendanceRecord.studentId == lr.student_id, AttendanceRecord.date == ds)
                    )
                )
            ).scalars().first()
            if existing:
                existing.status = target_status
                existing.method = "leave-od"
            else:
                db.add(AttendanceRecord(
                    studentId=lr.student_id,
                    name=lr.student_name,
                    cls=lr.cls or "General",
                    date=ds,
                    time="09:00",
                    confidence="1.00",
                    liveness_score=1.0,
                    status=target_status,
                    method="leave-od",
                    camera_id="portal",
                ))
            updated_days += 1
            cur += datetime.timedelta(days=1)

    await log_audit(
        db, current_user, f"{action.upper()}_LEAVE", "leave_request", str(leave_id),
        f"{action} {lr.leave_type} for {lr.student_id} ({updated_days} day(s) updated)"
    )
    await db.commit()
    return {"ok": True, "leave": _serialize_leave(lr), "updated_days": updated_days}
