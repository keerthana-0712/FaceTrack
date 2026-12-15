import datetime
import re
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..database import get_db
from ..models import AttendanceRecord, Setting, Student, WhatsAppLog
from ..security import require_role
from ..services.audit import log_audit
from ..services.notifications import (
    bridge_request,
    build_absence_message,
    build_wa_url,
    dispatch_with_fallback,
    get_auto_notify_config,
    run_auto_absence_notifications,
)

router = APIRouter(prefix="/api", tags=["Notifications & Bridge"])
settings = get_settings()


class NotifyPayload(BaseModel):
    studentId: Optional[str] = None
    message: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    studentName: Optional[str] = None


class AutoNotifyConfigPayload(BaseModel):
    enabled: bool = True
    cutoffTime: str = "17:00"
    requireSession: bool = True
    delaySec: int = 2


@router.get("/whatsapp/bridge/status", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def whatsapp_bridge_status():
    res = bridge_request("GET", "/status", timeout=4)
    res["bridgeUrl"] = settings.WA_BRIDGE_URL
    return res


@router.post("/whatsapp/bridge/reconnect", dependencies=[Depends(require_role(["admin"]))])
async def whatsapp_bridge_reconnect():
    return bridge_request("POST", "/reconnect", timeout=10)


@router.post("/whatsapp/bridge/logout", dependencies=[Depends(require_role(["admin"]))])
async def whatsapp_bridge_logout():
    return bridge_request("POST", "/logout", timeout=10)


@router.get("/notify/auto-config", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def notify_auto_config_get(db: AsyncSession = Depends(get_db)):
    return await get_auto_notify_config(db)


@router.put("/notify/auto-config")
async def notify_auto_config_put(
    payload: AutoNotifyConfigPayload,
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    cutoff = (payload.cutoffTime or "17:00").strip()
    if not re.match(r"^\d{2}:\d{2}$", cutoff):
        raise HTTPException(status_code=400, detail="cutoffTime must be HH:MM")

    for k, v in [
        ("auto_notify_enabled", "true" if payload.enabled else "false"),
        ("auto_notify_time", cutoff),
        ("auto_notify_require_session", "true" if payload.requireSession else "false"),
        ("auto_notify_delay_sec", str(max(0, min(30, payload.delaySec)))),
    ]:
        row = await db.get(Setting, k)
        if row:
            row.value = v
        else:
            db.add(Setting(key=k, value=v))
    await log_audit(db, current_user, "UPDATE_NOTIFY_CONFIG", "settings", "auto_notify", f"enabled={payload.enabled}, cutoff={cutoff}")
    await db.commit()
    return {"ok": True, "config": await get_auto_notify_config(db)}


@router.post("/notify/auto-run", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def notify_auto_run():
    return await run_auto_absence_notifications(manual_trigger=True)


@router.post("/notify/send")
async def notify_send(
    payload: NotifyPayload,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    """Priority order: WhatsApp Bridge -> SMS (Twilio) -> Email (SMTP/SendGrid) -> wa.me fallback."""
    today = datetime.date.today().strftime("%Y-%m-%d")
    student = await db.get(Student, payload.studentId) if payload.studentId else None

    phone = ((student.parentPhone or student.phone) if student else None) or payload.phone or ""
    email = ((student.parentEmail or student.email) if student else None) or payload.email or ""
    name = (student.name if student else None) or payload.studentName or "Student"
    cfg = await get_auto_notify_config(db)
    message = payload.message or (
        await build_absence_message(db, student, today, cfg["collegeName"])
        if student
        else f"[{cfg['collegeName']}] Dear Parent, your ward {name} was absent today ({today})."
    )

    if not phone and not email:
        raise HTTPException(status_code=400, detail=f"No parent phone or email found for {name}")

    subject = f"[{cfg['collegeName']}] Attendance Alert — {name} ({today})"
    res = await dispatch_with_fallback(phone, email, subject, message)

    if res.get("ok"):
        db.add(WhatsAppLog(
            student_id=payload.studentId,
            student_name=name,
            phone=res.get("recipient") or phone or email,
            message=message,
            status="sent",
            sid=res.get("sid"),
            sent_at=datetime.datetime.utcnow().isoformat(),
            sent_date=today,
            mode=res.get("mode"),
        ))
        await log_audit(db, current_user, "SEND_NOTIFICATION", "notification", payload.studentId or name, f"Sent via {res.get('channel')} ({res.get('mode')})")
        await db.commit()
        return {"ok": True, "channel": res.get("channel"), "mode": res.get("mode"), "id": res.get("sid"), "name": name}

    # Manual wa.me fallback when automated providers are offline/unconfigured
    wa_url = build_wa_url(phone, message) if phone else None
    db.add(WhatsAppLog(
        student_id=payload.studentId,
        student_name=name,
        phone=phone or email,
        message=message,
        status="manual" if wa_url else "failed",
        sid=None,
        sent_at=datetime.datetime.utcnow().isoformat(),
        sent_date=today,
        mode="manual" if wa_url else "failed",
        error=None if wa_url else res.get("error"),
    ))
    await db.commit()
    if wa_url:
        return {"ok": True, "mode": "manual", "channel": "whatsapp-web", "waUrl": wa_url, "name": name, "fallbackReason": res.get("error")}
    raise HTTPException(status_code=502, detail=res.get("error") or "All notification channels failed")


@router.post("/notify/send-all")
async def notify_send_all(
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    today = datetime.date.today().strftime("%Y-%m-%d")
    cfg = await get_auto_notify_config(db)
    students = (await db.execute(select(Student).order_by(Student.name))).scalars().all()
    present_ids = set(
        (
            await db.execute(
                select(AttendanceRecord.studentId).where(
                    AttendanceRecord.date == today,
                    AttendanceRecord.status.in_(["present", "late", "od", "excused"]),
                )
            )
        ).scalars().all()
    )
    absent = [s for s in students if s.id not in present_ids]

    results = []
    sent_count = 0
    for s in absent:
        phone = (s.parentPhone or s.phone or "").strip()
        email = (s.parentEmail or s.email or "").strip()
        if not phone and not email:
            continue
        message = await build_absence_message(db, s, today, cfg["collegeName"])
        subject = f"[{cfg['collegeName']}] Absence Alert — {s.name} ({today})"
        res = await dispatch_with_fallback(phone, email, subject, message)
        if res.get("ok"):
            sent_count += 1
            db.add(WhatsAppLog(
                student_id=s.id, student_name=s.name, phone=res.get("recipient") or phone or email,
                message=message, status="sent", sid=res.get("sid"),
                sent_at=datetime.datetime.utcnow().isoformat(), sent_date=today, mode=res.get("mode"),
            ))
            results.append({"studentId": s.id, "name": s.name, "ok": True, "channel": res.get("channel"), "mode": res.get("mode")})
        else:
            wa_url = build_wa_url(phone, message) if phone else None
            db.add(WhatsAppLog(
                student_id=s.id, student_name=s.name, phone=phone or email,
                message=message, status="manual" if wa_url else "failed", sid=None,
                sent_at=datetime.datetime.utcnow().isoformat(), sent_date=today,
                mode="manual" if wa_url else "failed", error=res.get("error"),
            ))
            results.append({"studentId": s.id, "name": s.name, "ok": bool(wa_url), "waUrl": wa_url, "error": res.get("error")})

    await log_audit(db, current_user, "SEND_ALL_NOTIFICATIONS", "notification", today, f"Dispatched alerts for {len(results)} absent student(s)")
    await db.commit()
    return {"ok": True, "sent": sent_count, "total": len(results), "results": results}


@router.get("/notify/status", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def notify_status():
    bridge = bridge_request("GET", "/status", timeout=3)
    bridge_connected = bool(bridge.get("reachable") and bridge.get("state") == "connected")
    twilio_configured = bool(settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN)
    email_configured = bool((settings.SMTP_USER and settings.SMTP_PASSWORD) or settings.SENDGRID_API_KEY)
    return {
        "configured": bridge_connected or twilio_configured or email_configured,
        "bridgeReachable": bool(bridge.get("reachable")),
        "bridgeConnected": bridge_connected,
        "bridgeState": bridge.get("state", "offline"),
        "bridgePhone": bridge.get("phone"),
        "bridgeName": bridge.get("name"),
        "twilioConfigured": twilio_configured,
        "emailConfigured": email_configured,
        "priorityOrder": ["whatsapp", "sms", "email"],
        "mode": "bridge" if bridge_connected else ("sms" if twilio_configured else ("email" if email_configured else "manual")),
    }


@router.get("/notify/log", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def notify_log(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(WhatsAppLog).order_by(WhatsAppLog.id.desc()).limit(100))).scalars().all()
    return [
        {
            "id": r.id,
            "student_id": r.student_id,
            "student_name": r.student_name,
            "phone": r.phone,
            "message": r.message,
            "status": r.status,
            "sid": r.sid,
            "sent_at": r.sent_at,
            "sent_date": r.sent_date,
            "mode": r.mode,
            "error": r.error,
        }
        for r in rows
    ]
