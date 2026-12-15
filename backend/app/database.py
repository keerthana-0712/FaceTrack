import datetime
import json
from typing import AsyncGenerator
from sqlalchemy import text, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import get_settings
from .models import (
    Base,
    Branch,
    CameraSource,
    ClassroomClass,
    Setting,
    Student,
    TimetableSlot,
    User,
)
from .security import hash_password

settings = get_settings()

connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
    connect_args=connect_args,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def _migrate_legacy_sqlite(conn) -> None:
    """Safely upgrade an existing facetrack.db schema without dropping user data."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return

    # 1. Migrate attendance table if it lacks the 'id' primary key column
    res = await conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='attendance'"))
    if res.fetchone():
        cols_res = await conn.execute(text("PRAGMA table_info(attendance)"))
        cols = {row[1] for row in cols_res.fetchall()}
        if "id" not in cols:
            await conn.execute(text("""
                CREATE TABLE attendance_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    studentId TEXT NOT NULL,
                    name TEXT DEFAULT '',
                    cls TEXT DEFAULT '',
                    subject TEXT DEFAULT '',
                    timetable_slot_id INTEGER,
                    date TEXT NOT NULL,
                    time TEXT DEFAULT '',
                    confidence TEXT DEFAULT '1.00',
                    liveness_score REAL DEFAULT 1.0,
                    status TEXT DEFAULT 'present',
                    method TEXT DEFAULT 'live',
                    camera_id TEXT DEFAULT 'webcam'
                )
            """))
            await conn.execute(text("""
                INSERT INTO attendance_new (studentId, name, cls, date, time, confidence, status, method)
                SELECT studentId, COALESCE(name,''), COALESCE(cls,''), date, COALESCE(time,''),
                       COALESCE(confidence,'1.00'), COALESCE(status,'present'), COALESCE(method,'live')
                FROM attendance
            """))
            await conn.execute(text("DROP TABLE attendance"))
            await conn.execute(text("ALTER TABLE attendance_new RENAME TO attendance"))
        else:
            for col, col_def in [
                ("subject", "TEXT DEFAULT ''"),
                ("timetable_slot_id", "INTEGER"),
                ("liveness_score", "REAL DEFAULT 1.0"),
                ("camera_id", "TEXT DEFAULT 'webcam'"),
            ]:
                if col not in cols:
                    await conn.execute(text(f"ALTER TABLE attendance ADD COLUMN {col} {col_def}"))

    # 2. Add missing columns to existing tables if present
    migrations = {
        "users": [
            ("student_id", "TEXT"),
            ("email", "TEXT DEFAULT ''"),
            ("phone", "TEXT DEFAULT ''"),
            ("created_at", "TEXT DEFAULT ''"),
        ],
        "students": [
            ("parentEmail", "TEXT DEFAULT ''"),
        ],
        "verification_queue": [
            ("subject", "TEXT DEFAULT ''"),
            ("timetable_slot_id", "INTEGER"),
            ("liveness_score", "REAL DEFAULT 0.0"),
        ],
        "whatsapp_log": [
            ("sent_date", "TEXT"),
            ("mode", "TEXT DEFAULT 'bridge'"),
            ("error", "TEXT"),
        ],
    }
    for tbl, col_list in migrations.items():
        tbl_exists = await conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name=:t"),
            {"t": tbl},
        )
        if tbl_exists.fetchone():
            cols_res = await conn.execute(text(f"PRAGMA table_info({tbl})"))
            existing = {r[1] for r in cols_res.fetchall()}
            for col, col_def in col_list:
                if col not in existing:
                    await conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col} {col_def}"))


async def init_db() -> None:
    async with engine.begin() as conn:
        await _migrate_legacy_sqlite(conn)
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        # Seed default users if missing
        for uname, pwd, name, role, stu_id in [
            ("admin", "admin123", "System Administrator", "admin", None),
            ("teacher", "teacher123", "Class Teacher", "teacher", None),
            ("student", "student123", "Student Portal Demo", "student", "STU001"),
            ("parent", "parent123", "Parent Portal Demo", "parent", "STU001"),
        ]:
            existing = await db.get(User, uname)
            if not existing:
                db.add(User(
                    username=uname,
                    password=hash_password(pwd),
                    name=name,
                    role=role,
                    student_id=stu_id,
                ))

        # Seed default classes
        cls_count = (await db.execute(select(ClassroomClass).limit(1))).first()
        if not cls_count:
            for c in ["CS301", "CS302", "EC301", "ME201"]:
                db.add(ClassroomClass(name=c))

        # Seed default branches
        br_count = (await db.execute(select(Branch).limit(1))).first()
        if not br_count:
            for b in [
                "Computer Science Engineering",
                "Computer Science & Engineering (AI & ML)",
                "Information Technology",
                "Data Science",
                "Cyber Security",
                "Electronics & Communication Engineering",
                "Electrical & Electronics Engineering",
                "Mechanical Engineering",
                "Civil Engineering",
                "MBA",
                "MCA",
            ]:
                db.add(Branch(name=b))

        # Seed default settings (always set ACE Engineering College if college_name unset)
        default_settings = {
            "college_name": settings.COLLEGE_NAME,
            "confidence_threshold": str(settings.DEFAULT_CONFIDENCE_THRESHOLD),
            "liveness_min_score": str(settings.DEFAULT_LIVENESS_MIN_SCORE),
            "late_cutoff_minutes": "15",
            "att_threshold": str(settings.DEFAULT_ATTENDANCE_THRESHOLD),
            "auto_notify_enabled": "true" if settings.AUTO_NOTIFY_ENABLED else "false",
            "auto_notify_time": settings.AUTO_NOTIFY_TIME,
            "auto_notify_require_session": "true",
            "auto_notify_delay_sec": "2",
            "auto_backup_enabled": "true" if settings.AUTO_BACKUP_ENABLED else "false",
            "auto_backup_time": settings.AUTO_BACKUP_TIME,
        }
        for k, v in default_settings.items():
            row = await db.get(Setting, k)
            if not row:
                db.add(Setting(key=k, value=v))
            elif k == "college_name" and row.value in ("", "FaceTrack College"):
                row.value = settings.COLLEGE_NAME

        # Seed sample timetable slots if empty
        tt_exists = (await db.execute(select(TimetableSlot).limit(1))).first()
        if not tt_exists:
            sample_slots = [
                TimetableSlot(cls="CS301", subject="Machine Learning", teacher_username="teacher", day_of_week=-1, start_time="09:00", end_time="10:00", late_after_minutes=15, room="Block A-301"),
                TimetableSlot(cls="CS301", subject="Computer Vision", teacher_username="teacher", day_of_week=-1, start_time="10:00", end_time="11:00", late_after_minutes=15, room="Block A-301"),
                TimetableSlot(cls="CS302", subject="Database Systems", teacher_username="teacher", day_of_week=-1, start_time="11:15", end_time="12:15", late_after_minutes=15, room="Block A-302"),
                TimetableSlot(cls="EC301", subject="Embedded Systems", teacher_username="teacher", day_of_week=-1, start_time="13:30", end_time="14:30", late_after_minutes=15, room="Block B-201"),
            ]
            db.add_all(sample_slots)

        # Seed default camera if empty
        cam_exists = (await db.execute(select(CameraSource).limit(1))).first()
        if not cam_exists:
            db.add(CameraSource(
                name="Primary Classroom Webcam",
                location="ACE Main Block",
                cls="CS301",
                source_type="webcam",
                stream_url="",
                is_active=True,
            ))

        # Seed sample students ONLY if students table is completely empty
        stu_exists = (await db.execute(select(Student).limit(1))).first()
        if not stu_exists:
            now_iso = datetime.datetime.utcnow().isoformat()
            db.add_all([
                Student(id="STU001", name="Arjun Sharma", cls="CS301", section="A", roll="01", branch="Computer Science Engineering", year="3rd Year", email="arjun@aceec.ac.in", phone="+919876543210", parentPhone="+919876543210", parentName="Mr. Raj Sharma", parentEmail="raj.sharma@example.com", enrolled=now_iso),
                Student(id="STU002", name="Priya Patel", cls="CS301", section="A", roll="02", branch="Computer Science Engineering", year="3rd Year", email="priya@aceec.ac.in", phone="+919876543211", parentPhone="+919876543211", parentName="Mrs. Sunita Patel", parentEmail="sunita.patel@example.com", enrolled=now_iso),
            ])

        await db.commit()
