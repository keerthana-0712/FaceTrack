import asyncio
import datetime
import json
import re
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Dict, Optional
from urllib.parse import quote

import requests
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..database import AsyncSessionLocal
from ..models import AttendanceRecord, Setting, Student, WhatsAppLog

settings = get_settings()
_auto_notify_lock = asyncio.Lock()


def format_phone(phone: str) -> str:
    cleaned = re.sub(r"[\s\-\(\)\+]", "", str(phone or ""))
    if cleaned.startswith("0") and len(cleaned) == 11:
        cleaned = "91" + cleaned[1:]
    elif len(cleaned) == 10:
        cleaned = "91" + cleaned
    return cleaned


def build_wa_url(phone: str, message: str) -> str:
    return f"https://wa.me/{format_phone(phone)}?text={quote(message)}"


def bridge_request(method: str, path: str, payload: Optional[dict] = None, timeout: int = 8) -> dict:
    headers = {}
    if settings.WA_BRIDGE_SECRET:
        headers["X-Bridge-Secret"] = settings.WA_BRIDGE_SECRET
    try:
        resp = requests.request(
            method,
            f"{settings.WA_BRIDGE_URL.rstrip('/')}{path}",
            json=payload,
            headers=headers,
            timeout=timeout,
        )
        data = resp.json() if resp.content else {}
        data["reachable"] = True
        data["httpStatus"] = resp.status_code
        return data
    except Exception as e:
        return {"ok": False, "reachable": False, "state": "offline", "error": str(e)}


def _send_twilio_sms(phone: str, message: str) -> dict:
    if not (settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN):
        return {"ok": False, "error": "Twilio credentials not configured"}
    try:
        from twilio.rest import Client

        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        to_num = phone if str(phone).startswith("+") else f"+{format_phone(phone)}"
        if settings.TWILIO_SMS_FROM:
            msg = client.messages.create(body=message, from_=settings.TWILIO_SMS_FROM, to=to_num)
        else:
            msg = client.messages.create(body=message, from_=settings.TWILIO_WHATSAPP_FROM, to=f"whatsapp:{to_num}")
        return {"ok": True, "sid": msg.sid}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _send_email(to_email: str, subject: str, message: str) -> dict:
    if not to_email:
        return {"ok": False, "error": "No parent/student email address"}

    # Try SendGrid first if configured
    if settings.SENDGRID_API_KEY:
        try:
            resp = requests.post(
                "https://api.sendgrid.com/v3/mail/send",
                headers={
                    "Authorization": f"Bearer {settings.SENDGRID_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "personalizations": [{"to": [{"email": to_email}]}],
                    "from": {"email": settings.SMTP_FROM_EMAIL or settings.SMTP_USER or "noreply@aceec.ac.in"},
                    "subject": subject,
                    "content": [{"type": "text/plain", "value": message}],
                },
                timeout=10,
            )
            if resp.status_code in (200, 202):
                return {"ok": True, "sid": f"sendgrid-{resp.status_code}"}
            return {"ok": False, "error": f"SendGrid HTTP {resp.status_code}: {resp.text}"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # Fallback to SMTP
    if not (settings.SMTP_USER and settings.SMTP_PASSWORD):
        return {"ok": False, "error": "SMTP/SendGrid credentials not configured"}
    try:
        msg = MIMEMultipart()
        msg["From"] = settings.SMTP_FROM_EMAIL or settings.SMTP_USER
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(message, "plain", "utf-8"))

        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=12) as server:
            server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return {"ok": True, "sid": "smtp-sent"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


async def dispatch_with_fallback(
    phone: str,
    email: str,
    subject: str,
    message: str,
) -> dict:
    """
    Priority order:
      1. WhatsApp (Self-Hosted Bridge)
      2. SMS (Twilio)
      3. Email (SMTP / SendGrid)
    """
    errors = []

    if phone:
        wa_res = await asyncio.to_thread(bridge_request, "POST", "/send", {"phone": phone, "message": message}, 15)
        if wa_res.get("ok"):
            return {"ok": True, "channel": "whatsapp", "mode": "bridge", "sid": wa_res.get("id"), "recipient": phone}
        errors.append(f"WhatsApp: {wa_res.get('error', 'offline')}")

        sms_res = await asyncio.to_thread(_send_twilio_sms, phone, message)
        if sms_res.get("ok"):
            return {"ok": True, "channel": "sms", "mode": "twilio-sms", "sid": sms_res.get("sid"), "recipient": phone}
        errors.append(f"SMS: {sms_res.get('error', 'unconfigured')}")
    else:
        errors.append("No phone number")

    if email:
        mail_res = await asyncio.to_thread(_send_email, email, subject, message)
        if mail_res.get("ok"):
            return {"ok": True, "channel": "email", "mode": "email", "sid": mail_res.get("sid"), "recipient": email}
        errors.append(f"Email: {mail_res.get('error', 'unconfigured')}")
    else:
        errors.append("No email address")

    return {"ok": False, "channel": "none", "mode": "failed", "error": " | ".join(errors), "recipient": phone or email}


async def get_auto_notify_config(db: AsyncSession) -> dict:
    rows = {r.key: r.value for r in (await db.execute(select(Setting))).scalars().all()}
    last_run = None
    if rows.get("auto_notify_last_run"):
        try:
            last_run = json.loads(rows["auto_notify_last_run"])
        except Exception:
            last_run = None
    return {
        "enabled": rows.get("auto_notify_enabled", "true") == "true",
        "cutoffTime": rows.get("auto_notify_time", settings.AUTO_NOTIFY_TIME),
        "requireSession": rows.get("auto_notify_require_session", "true") == "true",
        "delaySec": int(rows.get("auto_notify_delay_sec", "2") or "2"),
        "collegeName": rows.get("college_name", settings.COLLEGE_NAME),
        "lastRun": last_run,
    }


async def build_absence_message(db: AsyncSession, student: Student, today: str, college_name: str) -> str:
    total_days = (await db.execute(select(func.count(func.distinct(AttendanceRecord.date))))).scalar() or 0
    present_days = (
        await db.execute(
            select(func.count(func.distinct(AttendanceRecord.date))).where(
                AttendanceRecord.studentId == student.id,
                AttendanceRecord.status.in_(["present", "late", "od", "excused"]),
            )
        )
    ).scalar() or 0
    pct = round((present_days / total_days) * 100) if total_days else 0
    parent_name = student.parentName or "Parent/Guardian"
    extra_parts = [p for p in [student.cls, student.branch, student.year] if p]
    extra = f" ({', '.join(extra_parts)})" if extra_parts else ""
    if pct < 50:
        header = "🔴 *URGENT ATTENDANCE ALERT*"
        note = f"⚠️ Overall Attendance: *{pct}%* — CRITICAL (Below 50%). Immediate attention required."
    elif pct < 75:
        header = "🟡 *Attendance Warning*"
        note = f"📊 Overall Attendance: *{pct}%* (Below 75% threshold). Please ensure regular attendance."
    else:
        header = "ℹ️ *Absence Notification*"
        note = f"✅ Overall Attendance: *{pct}%*. Please ensure attendance in the next class."
    return (
        f"{header}\n[{college_name}]\n\n"
        f"Dear {parent_name},\n\n"
        f"Your ward *{student.name}*{extra} was *ABSENT* today ({today}).\n\n"
        f"{note}\n\n"
        f"— FaceTrack Attendance System"
    )


async def run_auto_absence_notifications(manual_trigger: bool = False) -> dict:
    async with _auto_notify_lock:
        today = datetime.date.today().strftime("%Y-%m-%d")
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        async with AsyncSessionLocal() as db:
            cfg = await get_auto_notify_config(db)
            if not manual_trigger and not cfg["enabled"]:
                return {"ok": False, "skipped": True, "reason": "Auto-alerts disabled"}

            present_rows = (
                await db.execute(
                    select(AttendanceRecord.studentId).where(
                        AttendanceRecord.date == today,
                        AttendanceRecord.status.in_(["present", "late", "od", "excused"]),
                    )
                )
            ).scalars().all()
            present_ids = set(present_rows)

            if cfg["requireSession"] and len(present_ids) == 0:
                summary = {
                    "date": today, "runAt": now_str, "sent": 0, "skipped": 0, "failed": 0,
                    "reason": "Waiting for at least 1 attendance record today (prevents holiday spam)",
                }
                if manual_trigger:
                    await _save_setting(db, "auto_notify_last_run", json.dumps(summary))
                    await db.commit()
                return {"ok": True, **summary}

            already_sent_ids = set(
                (
                    await db.execute(
                        select(WhatsAppLog.student_id).where(
                            WhatsAppLog.sent_date == today,
                            WhatsAppLog.status == "sent",
                        )
                    )
                ).scalars().all()
            )
            recent_failed_ids = set()
            if not manual_trigger:
                cutoff_fail = (datetime.datetime.utcnow() - datetime.timedelta(minutes=10)).isoformat()
                recent_failed_ids = set(
                    (
                        await db.execute(
                            select(WhatsAppLog.student_id).where(
                                WhatsAppLog.sent_date == today,
                                WhatsAppLog.status == "failed",
                                WhatsAppLog.sent_at >= cutoff_fail,
                            )
                        )
                    ).scalars().all()
                )

            students = (await db.execute(select(Student).order_by(Student.name))).scalars().all()
            absent_students = [s for s in students if s.id not in present_ids]

            sent_count = 0
            skipped_count = 0
            failed_count = 0
            details = []

            for s in absent_students:
                if s.id in already_sent_ids or s.id in recent_failed_ids:
                    skipped_count += 1
                    continue

                phone = (s.parentPhone or s.phone or "").strip()
                email = (s.parentEmail or s.email or "").strip()
                if not phone and not email:
                    skipped_count += 1
                    continue

                message = await build_absence_message(db, s, today, cfg["collegeName"])
                subject = f"[{cfg['collegeName']}] Absence Alert — {s.name} ({today})"
                res = await dispatch_with_fallback(phone, email, subject, message)

                ok = bool(res.get("ok"))
                status_val = "sent" if ok else "failed"
                mode_val = f"auto-{res.get('mode', 'failed')}" if ok else "auto-failed"
                err_msg = None if ok else res.get("error")

                db.add(WhatsAppLog(
                    student_id=s.id,
                    student_name=s.name,
                    phone=res.get("recipient") or phone or email,
                    message=message,
                    status=status_val,
                    sid=res.get("sid"),
                    sent_at=datetime.datetime.utcnow().isoformat(),
                    sent_date=today,
                    mode=mode_val,
                    error=err_msg,
                ))
                await db.commit()

                if ok:
                    sent_count += 1
                    already_sent_ids.add(s.id)
                else:
                    failed_count += 1

                details.append({
                    "studentId": s.id,
                    "name": s.name,
                    "channel": res.get("channel"),
                    "status": status_val,
                    "error": err_msg,
                })
                if cfg["delaySec"] > 0:
                    await asyncio.sleep(cfg["delaySec"])

            summary = {
                "date": today,
                "runAt": now_str,
                "sent": sent_count,
                "skipped": skipped_count,
                "failed": failed_count,
                "reason": "Completed",
            }
            await _save_setting(db, "auto_notify_last_run", json.dumps(summary))
            await db.commit()
            return {"ok": True, **summary, "details": details}


async def _save_setting(db: AsyncSession, key: str, value: str) -> None:
    existing = await db.get(Setting, key)
    if existing:
        existing.value = value
    else:
        db.add(Setting(key=key, value=value))
