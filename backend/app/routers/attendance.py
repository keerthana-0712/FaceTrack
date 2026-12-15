import datetime
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..database import get_db, init_db
from ..models import (
    AttendanceRecord,
    Branch,
    ClassroomClass,
    Setting,
    Student,
    TimetableSlot,
    VerificationQueue,
)
from ..security import get_current_user, require_role
from ..services.audit import log_audit

router = APIRouter(prefix="/api", tags=["Attendance & Recognition"])
settings = get_settings()


class LivenessPayload(BaseModel):
    liveness_score: float
    blink_detected: Optional[bool] = False
    motion_delta: Optional[float] = 0.0
    student_id: Optional[str] = None
    camera_id: Optional[str] = "webcam"


class AttendancePayload(BaseModel):
    studentId: str
    name: Optional[str] = ""
    cls: Optional[str] = ""
    subject: Optional[str] = ""
    timetable_slot_id: Optional[int] = None
    date: str
    time: Optional[str] = ""
    confidence: Optional[str] = "1.00"
    liveness_score: Optional[float] = 1.0
    status: Optional[str] = None  # auto-determined (present vs late) if omitted
    method: Optional[str] = "live"
    camera_id: Optional[str] = "webcam"


class BulkAttendancePayload(BaseModel):
    records: List[AttendancePayload]


class ManualAttendancePayload(BaseModel):
    studentId: str
    date: str
    cls: Optional[str] = ""
    subject: Optional[str] = ""
    timetable_slot_id: Optional[int] = None
    status: str = "present"  # present | late | absent | excused | od
    time: Optional[str] = ""


class VerificationCreatePayload(BaseModel):
    candidateId: Optional[str] = ""
    candidateName: Optional[str] = "Unknown"
    cls: Optional[str] = ""
    subject: Optional[str] = ""
    timetable_slot_id: Optional[int] = None
    date: str
    time: Optional[str] = ""
    confidence: Optional[str] = "0.00"
    liveness_score: Optional[float] = 0.0
    snapshot: Optional[str] = None


class VerificationResolvePayload(BaseModel):
    action: str  # approve | reject
    studentId: Optional[str] = None
    cls: Optional[str] = None
    status: Optional[str] = "present"  # present | late


def _serialize_att(r: AttendanceRecord) -> dict:
    return {
        "id": r.id,
        "studentId": r.studentId,
        "name": r.name or "",
        "cls": r.cls or "",
        "subject": r.subject or "",
        "timetable_slot_id": r.timetable_slot_id,
        "date": r.date,
        "time": r.time or "",
        "confidence": r.confidence or "1.00",
        "liveness_score": r.liveness_score if r.liveness_score is not None else 1.0,
        "status": r.status or "present",
        "method": r.method or "live",
        "camera_id": r.camera_id or "webcam",
    }


def _serialize_ver(v: VerificationQueue) -> dict:
    return {
        "id": v.id,
        "candidateId": v.candidateId or "",
        "candidateName": v.candidateName or "Unknown",
        "cls": v.cls or "",
        "subject": v.subject or "",
        "timetable_slot_id": v.timetable_slot_id,
        "date": v.date,
        "time": v.time or "",
        "confidence": v.confidence or "0.00",
        "liveness_score": v.liveness_score or 0.0,
        "snapshot": v.snapshot,
        "status": v.status or "pending",
        "reviewedBy": v.reviewedBy,
        "reviewedAt": v.reviewedAt,
        "createdAt": v.createdAt,
    }


async def _get_setting_float(db: AsyncSession, key: str, default: float) -> float:
    row = await db.get(Setting, key)
    if not row:
        return default
    try:
        return float(row.value)
    except Exception:
        return default


async def _determine_arrival_status(
    db: AsyncSession,
    time_str: str,
    timetable_slot_id: Optional[int],
    requested_status: Optional[str],
) -> str:
    if requested_status in ("present", "late", "absent", "excused", "od"):
        return requested_status

    hm = (time_str or datetime.datetime.now().strftime("%H:%M"))[:5]
    if timetable_slot_id:
        slot = await db.get(TimetableSlot, timetable_slot_id)
        if slot and slot.start_time:
            try:
                start_dt = datetime.datetime.strptime(slot.start_time, "%H:%M")
                cutoff_dt = start_dt + datetime.timedelta(minutes=slot.late_after_minutes or 15)
                if hm > cutoff_dt.strftime("%H:%M"):
                    return "late"
            except Exception:
                pass
            return "present"

    cutoff_row = await db.get(Setting, "late_cutoff_time")
    cutoff_hm = (cutoff_row.value if cutoff_row and cutoff_row.value else settings.DEFAULT_LATE_CUTOFF_TIME)[:5]
    return "late" if hm > cutoff_hm else "present"


@router.post("/recognition/liveness")
async def verify_liveness(
    payload: LivenessPayload,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Accepts frontend liveness score (blink + motion analysis) and validates against Admin threshold."""
    min_score = await _get_setting_float(db, "liveness_min_score", settings.DEFAULT_LIVENESS_MIN_SCORE)
    passed = payload.liveness_score >= min_score
    return {
        "ok": True,
        "passed": passed,
        "liveness_score": round(payload.liveness_score, 3),
        "threshold": min_score,
        "blink_detected": payload.blink_detected,
        "motion_delta": payload.motion_delta,
        "message": "Liveness verified" if passed else f"Spoof check failed (score {payload.liveness_score:.2f} < {min_score:.2f})",
    }


@router.get("/attendance")
async def list_attendance(
    date: Optional[str] = None,
    cls: Optional[str] = None,
    subject: Optional[str] = None,
    studentId: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(AttendanceRecord).order_by(AttendanceRecord.date.desc(), AttendanceRecord.time.desc())
    if current_user.get("role") in ("student", "parent"):
        sid = current_user.get("student_id")
        if not sid:
            return []
        q = q.where(AttendanceRecord.studentId == sid)
    elif studentId:
        q = q.where(AttendanceRecord.studentId == studentId)

    if date:
        q = q.where(AttendanceRecord.date == date)
    if cls:
        q = q.where(AttendanceRecord.cls == cls)
    if subject:
        q = q.where(AttendanceRecord.subject == subject)

    rows = (await db.execute(q)).scalars().all()
    return [_serialize_att(r) for r in rows]


async def _upsert_attendance(db: AsyncSession, rec: AttendancePayload) -> tuple[AttendanceRecord, bool]:
    # Deduplicate by (studentId, date, timetable_slot_id/subject) so period-wise attendance works
    conds = [AttendanceRecord.studentId == rec.studentId, AttendanceRecord.date == rec.date]
    if rec.timetable_slot_id is not None:
        conds.append(AttendanceRecord.timetable_slot_id == rec.timetable_slot_id)
    elif rec.subject:
        conds.append(AttendanceRecord.subject == rec.subject)
    elif rec.cls:
        conds.append(AttendanceRecord.cls == rec.cls)

    existing = (await db.execute(select(AttendanceRecord).where(and_(*conds)))).scalars().first()
    if existing:
        return existing, True

    stu = await db.get(Student, rec.studentId)
    time_str = rec.time or datetime.datetime.now().strftime("%H:%M")
    status_val = await _determine_arrival_status(db, time_str, rec.timetable_slot_id, rec.status)
    cls_val = rec.cls or (stu.cls if stu else "") or "General"
    subj_val = rec.subject or ""
    if rec.timetable_slot_id and not subj_val:
        slot = await db.get(TimetableSlot, rec.timetable_slot_id)
        if slot:
            subj_val = slot.subject
            if not rec.cls:
                cls_val = slot.cls

    row = AttendanceRecord(
        studentId=rec.studentId,
        name=rec.name or (stu.name if stu else rec.studentId),
        cls=cls_val,
        subject=subj_val,
        timetable_slot_id=rec.timetable_slot_id,
        date=rec.date,
        time=time_str,
        confidence=str(rec.confidence or "1.00"),
        liveness_score=float(rec.liveness_score if rec.liveness_score is not None else 1.0),
        status=status_val,
        method=rec.method or "live",
        camera_id=rec.camera_id or "webcam",
    )
    db.add(row)
    return row, False


@router.post("/attendance")
async def mark_attendance(
    rec: AttendancePayload,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    min_live = await _get_setting_float(db, "liveness_min_score", settings.DEFAULT_LIVENESS_MIN_SCORE)
    if rec.method == "live" and rec.liveness_score is not None and rec.liveness_score < min_live:
        raise HTTPException(
            status_code=400,
            detail=f"Liveness score {rec.liveness_score:.2f} below required minimum {min_live:.2f}",
        )

    row, duplicate = await _upsert_attendance(db, rec)
    if duplicate:
        return {"ok": True, "duplicate": True, "record": _serialize_att(row)}
    await db.flush()
    await log_audit(db, current_user, "MARK_ATTENDANCE", "attendance", f"{row.studentId}:{row.date}", f"Status={row.status}, method={row.method}, subject={row.subject or row.cls}")
    await db.commit()
    return {"ok": True, "duplicate": False, "record": _serialize_att(row)}


@router.post("/attendance/bulk")
async def bulk_mark_attendance(
    payload: BulkAttendancePayload,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    """Used by both multi-face detection (5-10 faces/frame) and the Offline Edge Sync queue."""
    inserted = 0
    records_out = []
    for rec in payload.records:
        row, duplicate = await _upsert_attendance(db, rec)
        if not duplicate:
            inserted += 1
        records_out.append(_serialize_att(row))
    await log_audit(db, current_user, "BULK_ATTENDANCE", "attendance", "bulk", f"Synced/marked {inserted} of {len(payload.records)} records")
    await db.commit()
    return {"ok": True, "inserted": inserted, "records": records_out}


@router.post("/attendance/manual")
async def manual_attendance(
    payload: ManualAttendancePayload,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    st_val = payload.status.strip().lower()
    if st_val not in ("present", "late", "absent", "excused", "od"):
        raise HTTPException(status_code=400, detail="Invalid attendance status")

    student = await db.get(Student, payload.studentId)
    if not student:
        raise HTTPException(status_code=404, detail=f"Student '{payload.studentId}' not found")

    conds = [AttendanceRecord.studentId == payload.studentId, AttendanceRecord.date == payload.date]
    if payload.timetable_slot_id is not None:
        conds.append(AttendanceRecord.timetable_slot_id == payload.timetable_slot_id)
    elif payload.subject:
        conds.append(AttendanceRecord.subject == payload.subject)

    if st_val == "absent":
        res = await db.execute(delete(AttendanceRecord).where(and_(*conds)))
        await log_audit(db, current_user, "MANUAL_ABSENT", "attendance", f"{payload.studentId}:{payload.date}", f"Marked absent (deleted {res.rowcount} record)")
        await db.commit()
        return {"ok": True, "status": "absent", "deleted": res.rowcount}

    cls_val = payload.cls or student.cls or "General"
    time_str = payload.time or datetime.datetime.now().strftime("%H:%M")
    existing = (await db.execute(select(AttendanceRecord).where(and_(*conds)))).scalars().first()
    if existing:
        existing.name = student.name
        existing.cls = cls_val
        existing.subject = payload.subject or existing.subject
        existing.time = time_str
        existing.confidence = "1.00"
        existing.liveness_score = 1.0
        existing.status = st_val
        existing.method = "manual"
        row = existing
    else:
        row = AttendanceRecord(
            studentId=student.id,
            name=student.name,
            cls=cls_val,
            subject=payload.subject or "",
            timetable_slot_id=payload.timetable_slot_id,
            date=payload.date,
            time=time_str,
            confidence="1.00",
            liveness_score=1.0,
            status=st_val,
            method="manual",
            camera_id="manual",
        )
        db.add(row)
        await db.flush()

    await log_audit(db, current_user, "MANUAL_ATTENDANCE", "attendance", f"{student.id}:{payload.date}", f"Manually set status={st_val} for {student.name}")
    await db.commit()
    return {"ok": True, "status": st_val, "record": _serialize_att(row)}


@router.delete("/attendance/today")
async def clear_today(
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    today = datetime.date.today().strftime("%Y-%m-%d")
    res = await db.execute(delete(AttendanceRecord).where(AttendanceRecord.date == today))
    await log_audit(db, current_user, "CLEAR_TODAY_ATTENDANCE", "attendance", today, f"Deleted {res.rowcount} records")
    await db.commit()
    return {"ok": True, "deleted": res.rowcount}


# ─── Manual Verification Queue ────────────────────────────────
@router.get("/verifications", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def list_verifications(status: Optional[str] = "pending", db: AsyncSession = Depends(get_db)):
    q = select(VerificationQueue).order_by(VerificationQueue.id.desc()).limit(100)
    if status and status != "all":
        q = q.where(VerificationQueue.status == status)
    rows = (await db.execute(q)).scalars().all()
    return [_serialize_ver(r) for r in rows]


@router.post("/verifications", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def create_verification(payload: VerificationCreatePayload, db: AsyncSession = Depends(get_db)):
    item = VerificationQueue(
        candidateId=payload.candidateId or "",
        candidateName=payload.candidateName or "Unknown",
        cls=payload.cls or "",
        subject=payload.subject or "",
        timetable_slot_id=payload.timetable_slot_id,
        date=payload.date,
        time=payload.time or datetime.datetime.now().strftime("%H:%M"),
        confidence=payload.confidence or "0.00",
        liveness_score=payload.liveness_score or 0.0,
        snapshot=payload.snapshot,
        status="pending",
        createdAt=datetime.datetime.utcnow().isoformat(),
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return {"ok": True, "item": _serialize_ver(item)}


@router.post("/verifications/{vid}/resolve")
async def resolve_verification(
    vid: int,
    payload: VerificationResolvePayload,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    action = payload.action.strip().lower()
    if action not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="action must be 'approve' or 'reject'")

    item = await db.get(VerificationQueue, vid)
    if not item:
        raise HTTPException(status_code=404, detail="Verification item not found")

    now_iso = datetime.datetime.utcnow().isoformat()
    reviewer = current_user.get("username", "staff")

    if action == "reject":
        item.status = "rejected"
        item.reviewedBy = reviewer
        item.reviewedAt = now_iso
        await log_audit(db, current_user, "REJECT_VERIFICATION", "verification", str(vid), f"Rejected candidate {item.candidateName}")
        await db.commit()
        return {"ok": True, "status": "rejected"}

    target_id = (payload.studentId or item.candidateId or "").strip()
    if not target_id:
        raise HTTPException(status_code=400, detail="Select a student to approve verification")
    student = await db.get(Student, target_id)
    if not student:
        raise HTTPException(status_code=404, detail=f"Student '{target_id}' not found")

    cls_val = payload.cls or item.cls or student.cls or "General"
    time_str = item.time or datetime.datetime.now().strftime("%H:%M")
    status_val = payload.status if payload.status in ("present", "late") else "present"

    att_row, duplicate = await _upsert_attendance(
        db,
        AttendancePayload(
            studentId=target_id,
            name=student.name,
            cls=cls_val,
            subject=item.subject or "",
            timetable_slot_id=item.timetable_slot_id,
            date=item.date,
            time=time_str,
            confidence=item.confidence or "1.00",
            liveness_score=item.liveness_score or 1.0,
            status=status_val,
            method="verified",
        ),
    )
    if duplicate:
        att_row.status = status_val
        att_row.method = "verified"

    item.status = "approved"
    item.candidateId = target_id
    item.candidateName = student.name
    item.reviewedBy = reviewer
    item.reviewedAt = now_iso

    await log_audit(db, current_user, "APPROVE_VERIFICATION", "verification", str(vid), f"Approved verification -> {student.name} ({target_id}) on {item.date}")
    await db.commit()
    return {"ok": True, "status": "approved", "record": _serialize_att(att_row)}


@router.delete("/verifications")
async def clear_verifications(
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(delete(VerificationQueue))
    await log_audit(db, current_user, "CLEAR_VERIFICATIONS", "verification", "all", "Cleared verification queue")
    await db.commit()
    return {"ok": True}


@router.delete("/db")
async def reset_database(
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(delete(AttendanceRecord))
    await db.execute(delete(VerificationQueue))
    await db.execute(delete(Student))
    await log_audit(db, current_user, "RESET_DB", "system", "all", "Cleared students, attendance, and verification queue")
    await db.commit()
    await init_db()
    return {"ok": True}
