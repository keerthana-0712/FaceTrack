import datetime
import os
import shutil
import subprocess
from typing import Optional
from urllib.parse import urlparse

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from ..config import get_settings
from ..database import AsyncSessionLocal
from ..models import Setting
from .notifications import get_auto_notify_config, run_auto_absence_notifications
from .reports import save_scheduled_pdf_report

settings = get_settings()
scheduler: Optional[AsyncIOScheduler] = None
BACKUPS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "backups")


async def run_database_backup() -> dict:
    os.makedirs(BACKUPS_DIR, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    db_url = settings.DATABASE_URL

    if db_url.startswith("sqlite"):
        db_path = db_url.split("///", 1)[-1]
        if not os.path.isabs(db_path):
            db_path = os.path.abspath(db_path)
        if not os.path.exists(db_path):
            return {"ok": False, "error": f"SQLite DB not found at {db_path}"}
        dest = os.path.join(BACKUPS_DIR, f"facetrack_backup_{stamp}.db")
        shutil.copy2(db_path, dest)
        return {"ok": True, "type": "sqlite", "file": dest}

    # PostgreSQL backup via pg_dump if available
    parsed = urlparse(db_url.replace("+asyncpg", ""))
    dest = os.path.join(BACKUPS_DIR, f"facetrack_pg_{stamp}.sql")
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = parsed.password
    cmd = [
        "pg_dump",
        "-h", parsed.hostname or "localhost",
        "-p", str(parsed.port or 5432),
        "-U", parsed.username or "postgres",
        "-d", (parsed.path or "/facetrack").lstrip("/"),
        "-f", dest,
    ]
    try:
        subprocess.run(cmd, env=env, check=True, timeout=60)
        return {"ok": True, "type": "postgres", "file": dest}
    except Exception as e:
        return {"ok": False, "type": "postgres", "error": str(e)}


async def _scheduled_daily_notify_job():
    try:
        async with AsyncSessionLocal() as db:
            cfg = await get_auto_notify_config(db)
        if not cfg["enabled"]:
            return
        now_hm = datetime.datetime.now().strftime("%H:%M")
        if now_hm >= (cfg["cutoffTime"] or "17:00"):
            await run_auto_absence_notifications(manual_trigger=False)
    except Exception as e:
        print(f"[APScheduler] Auto-notify error: {e}")


async def _scheduled_weekly_report_job():
    try:
        if settings.AUTO_REPORT_ENABLED:
            path = await save_scheduled_pdf_report("Weekly")
            print(f"[APScheduler] Generated weekly PDF report: {path}")
    except Exception as e:
        print(f"[APScheduler] Weekly report error: {e}")


async def _scheduled_monthly_report_job():
    try:
        if settings.AUTO_REPORT_ENABLED:
            path = await save_scheduled_pdf_report("Monthly")
            print(f"[APScheduler] Generated monthly PDF report: {path}")
    except Exception as e:
        print(f"[APScheduler] Monthly report error: {e}")


async def _scheduled_backup_job():
    try:
        async with AsyncSessionLocal() as db:
            enabled_row = await db.get(Setting, "auto_backup_enabled")
            enabled = (enabled_row.value == "true") if enabled_row else settings.AUTO_BACKUP_ENABLED
        if enabled:
            res = await run_database_backup()
            print(f"[APScheduler] Daily DB backup: {res}")
    except Exception as e:
        print(f"[APScheduler] Backup error: {e}")


def start_scheduler() -> AsyncIOScheduler:
    global scheduler
    if scheduler and scheduler.running:
        return scheduler
    scheduler = AsyncIOScheduler()
    # Check every 1 minute for cutoff time (handles UI edits to cutoff time dynamically)
    scheduler.add_job(_scheduled_daily_notify_job, "interval", minutes=1, id="daily_absent_alerts", replace_existing=True)
    # Weekly PDF report every Friday at 18:00
    scheduler.add_job(_scheduled_weekly_report_job, "cron", day_of_week="fri", hour=18, minute=0, id="weekly_pdf_report", replace_existing=True)
    # Monthly PDF report on 1st of month at 08:00
    scheduler.add_job(_scheduled_monthly_report_job, "cron", day=1, hour=8, minute=0, id="monthly_pdf_report", replace_existing=True)
    # Automated daily DB backup at 23:00
    scheduler.add_job(_scheduled_backup_job, "cron", hour=23, minute=0, id="daily_db_backup", replace_existing=True)
    scheduler.start()
    return scheduler


def stop_scheduler() -> None:
    global scheduler
    if scheduler and scheduler.running:
        scheduler.shutdown(wait=False)
        scheduler = None
