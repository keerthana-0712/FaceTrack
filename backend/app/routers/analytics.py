import csv
import datetime
import io
from typing import Optional
from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import AttendanceRecord, AuditLog, ClassroomClass, Setting, Student
from ..security import get_current_user, require_role
from ..services.audit import log_audit
from ..services.reports import (
    _compute_student_stats,
    _fetch_filtered_data,
    _get_college_and_threshold,
    generate_college_register_pdf,
    generate_excel_report,
    generate_summary_pdf_report,
)
from ..services import scheduler as scheduler_service
from ..services.scheduler import run_database_backup

router = APIRouter(prefix="/api", tags=["Analytics, Audit & Exports"])


@router.get("/analytics/summary")
async def analytics_summary(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    cls: Optional[str] = None,
    branch: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sid = current_user.get("student_id") if current_user.get("role") in ("student", "parent") else None
    college, threshold = await _get_college_and_threshold(db)
    students, records, all_dates = await _fetch_filtered_data(db, date_from, date_to, cls, branch, sid)
    stats = _compute_student_stats(students, records, all_dates, threshold)
    defaulters = [s for s in stats if s["is_defaulter"]]
    avg_pct = round(sum(s["pct"] for s in stats) / len(stats), 1) if stats else 0.0

    today = datetime.date.today().strftime("%Y-%m-%d")
    today_recs = [r for r in records if r.date == today]
    present_today = len({r.studentId for r in today_recs if r.status in ("present", "late", "od", "excused")})
    late_today = len({r.studentId for r in today_recs if r.status == "late"})

    return {
        "college_name": college,
        "att_threshold": threshold,
        "total_students": len(students),
        "present_today": present_today,
        "late_today": late_today,
        "absent_today": max(0, len(students) - present_today),
        "avg_pct": avg_pct,
        "defaulters_count": len(defaulters),
        "defaulters": defaulters,
        "students": stats,
        "total_days": len(all_dates),
    }


@router.get("/analytics/heatmap", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def analytics_heatmap(days: int = 14, db: AsyncSession = Depends(get_db)):
    """Class x Date attendance percentage matrix for the heatmap dashboard."""
    days = max(1, min(60, days))
    today = datetime.date.today()
    date_list = [(today - datetime.timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days - 1, -1, -1)]

    classes = list((await db.execute(select(ClassroomClass.name).order_by(ClassroomClass.name))).scalars().all())
    students = (await db.execute(select(Student))).scalars().all()
    records = (
        await db.execute(
            select(AttendanceRecord).where(AttendanceRecord.date >= date_list[0])
        )
    ).scalars().all()

    stu_by_cls = {c: [s.id for s in students if s.cls == c] for c in classes}
    present_statuses = {"present", "late", "od", "excused"}

    matrix = []
    for c in classes:
        total_in_cls = len(stu_by_cls.get(c, []))
        cells = []
        for d in date_list:
            matched = {
                r.studentId
                for r in records
                if r.date == d and r.cls == c and (r.status or "present") in present_statuses
            }
            pct = round((len(matched) / total_in_cls) * 100) if total_in_cls else 0
            cells.append({"date": d, "present": len(matched), "total": total_in_cls, "pct": pct})
        matrix.append({"cls": c, "total_students": total_in_cls, "days": cells})

    return {"dates": date_list, "classes": matrix}


@router.get("/audit-logs", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def list_audit_logs(limit: int = 150, db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(500, max(1, limit))))
    ).scalars().all()
    return [
        {
            "id": a.id,
            "actor_username": a.actor_username,
            "actor_role": a.actor_role,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "details": a.details,
            "created_at": a.created_at,
        }
        for a in rows
    ]


@router.get("/export/excel", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def export_excel(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    cls: Optional[str] = None,
    branch: Optional[str] = None,
    student_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    data = await generate_excel_report(db, date_from, date_to, cls, branch, student_id)
    fname = f"facetrack_attendance_{datetime.date.today().strftime('%Y-%m-%d')}.xlsx"
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


@router.get("/export/pdf/register", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def export_pdf_register(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    cls: Optional[str] = None,
    branch: Optional[str] = None,
    student_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    pdf_bytes = await generate_college_register_pdf(db, date_from, date_to, cls, branch, student_id)
    fname = f"ace_attendance_register_{datetime.date.today().strftime('%Y-%m-%d')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


@router.get("/export/pdf/summary", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def export_pdf_summary(period: str = "Weekly", db: AsyncSession = Depends(get_db)):
    pdf_bytes = await generate_summary_pdf_report(db, period_label=period)
    fname = f"ace_{period.lower()}_report_{datetime.date.today().strftime('%Y-%m-%d')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


@router.get("/export/attendance.csv", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def export_attendance_csv(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    cls: Optional[str] = None,
    branch: Optional[str] = None,
    student_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    students, records, _ = await _fetch_filtered_data(db, date_from, date_to, cls, branch, student_id)
    stu_map = {s.id: s for s in students}
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Student ID", "Name", "Class", "Subject", "Branch", "Year", "Roll", "Date", "Time", "Confidence", "Liveness", "Status", "Method", "Camera"])
    for r in records:
        s = stu_map.get(r.studentId)
        writer.writerow([
            r.studentId, r.name, r.cls, r.subject,
            s.branch if s else "", s.year if s else "", s.roll if s else "",
            r.date, r.time, r.confidence, r.liveness_score, r.status, r.method, r.camera_id,
        ])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=facetrack_attendance.csv"},
    )


@router.get("/export/students.csv", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def export_students_csv(db: AsyncSession = Depends(get_db)):
    students = (await db.execute(select(Student).order_by(Student.name))).scalars().all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Name", "Class", "Section", "Roll", "Branch", "Year", "Email", "Phone", "Parent Phone", "Parent Name", "Parent Email", "Enrolled"])
    for s in students:
        writer.writerow([s.id, s.name, s.cls, s.section, s.roll, s.branch, s.year, s.email, s.phone, s.parentPhone, s.parentName, s.parentEmail, s.enrolled])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=facetrack_students.csv"},
    )


@router.post("/admin/backup")
async def trigger_backup(
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    res = await run_database_backup()
    await log_audit(db, current_user, "MANUAL_BACKUP", "system", "database", str(res))
    await db.commit()
    return res


@router.get("/admin/scheduler-status", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def get_scheduler_status():
    sched = scheduler_service.scheduler
    if not sched or not sched.running:
        return {"running": False, "jobs": []}
    return {
        "running": True,
        "jobs": [
            {
                "id": job.id,
                "next_run_time": job.next_run_time.isoformat() if job.next_run_time else None,
                "trigger": str(job.trigger),
            }
            for job in sched.get_jobs()
        ],
    }
