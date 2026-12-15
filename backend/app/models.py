from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text, Boolean
from sqlalchemy.orm import DeclarativeBase
import datetime


def utc_now() -> datetime.datetime:
    return datetime.datetime.utcnow()


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    username = Column(String(80), primary_key=True)
    password = Column(String(255), nullable=False)
    name = Column(String(160), default="")
    role = Column(String(32), nullable=False, default="teacher")  # admin | teacher | student | parent
    student_id = Column(String(64), nullable=True)  # links student/parent account to a student record
    email = Column(String(160), default="")
    phone = Column(String(40), default="")
    created_at = Column(String(40), default=lambda: utc_now().isoformat())


class Student(Base):
    __tablename__ = "students"

    id = Column(String(64), primary_key=True)
    name = Column(String(160), nullable=False)
    cls = Column(String(64), default="")
    section = Column(String(32), default="")
    roll = Column(String(32), default="")
    branch = Column(String(120), default="")
    year = Column(String(32), default="")
    email = Column(String(160), default="")
    phone = Column(String(40), default="")
    parentPhone = Column(String(40), default="")
    parentName = Column(String(160), default="")
    parentEmail = Column(String(160), default="")
    # JSON string storing { descriptor: [...], descriptors: [[...], ...], photo: "data:...", photos: [...] }
    face = Column(Text, nullable=True)
    enrolled = Column(String(40), default=lambda: utc_now().isoformat())


class ClassroomClass(Base):
    __tablename__ = "classes"

    name = Column(String(64), primary_key=True)


class Branch(Base):
    __tablename__ = "branches"

    name = Column(String(120), primary_key=True)


class TimetableSlot(Base):
    __tablename__ = "timetable_slots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cls = Column(String(64), nullable=False)
    subject = Column(String(120), nullable=False)
    teacher_username = Column(String(80), default="teacher")
    day_of_week = Column(Integer, nullable=False, default=0)  # 0=Mon .. 6=Sun, or -1=Daily
    start_time = Column(String(10), nullable=False)  # HH:MM
    end_time = Column(String(10), nullable=False)    # HH:MM
    late_after_minutes = Column(Integer, nullable=False, default=15)
    room = Column(String(64), default="")


class AttendanceRecord(Base):
    __tablename__ = "attendance"

    id = Column(Integer, primary_key=True, autoincrement=True)
    studentId = Column(String(64), ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(160), default="")
    cls = Column(String(64), default="", index=True)
    subject = Column(String(120), default="")
    timetable_slot_id = Column(Integer, nullable=True)
    date = Column(String(20), nullable=False, index=True)
    time = Column(String(16), default="")
    confidence = Column(String(16), default="1.00")
    liveness_score = Column(Float, default=1.0)
    status = Column(String(24), default="present")  # present | late | absent | excused | od
    method = Column(String(32), default="live")     # live | manual | verified | offline-sync | leave-od | demo
    camera_id = Column(String(64), default="webcam")


class LeaveRequest(Base):
    __tablename__ = "leave_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    student_id = Column(String(64), ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    student_name = Column(String(160), default="")
    cls = Column(String(64), default="")
    leave_type = Column(String(24), nullable=False, default="medical")  # medical | od | personal
    start_date = Column(String(20), nullable=False)
    end_date = Column(String(20), nullable=False)
    reason = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default="pending")  # pending | approved | rejected
    submitted_by = Column(String(80), default="")
    reviewed_by = Column(String(80), nullable=True)
    review_note = Column(Text, default="")
    created_at = Column(String(40), default=lambda: utc_now().isoformat())
    reviewed_at = Column(String(40), nullable=True)


class VerificationQueue(Base):
    __tablename__ = "verification_queue"

    id = Column(Integer, primary_key=True, autoincrement=True)
    candidateId = Column(String(64), default="")
    candidateName = Column(String(160), default="Unknown")
    cls = Column(String(64), default="")
    subject = Column(String(120), default="")
    timetable_slot_id = Column(Integer, nullable=True)
    date = Column(String(20), nullable=False)
    time = Column(String(16), default="")
    confidence = Column(String(16), default="0.00")
    liveness_score = Column(Float, default=0.0)
    snapshot = Column(Text, nullable=True)
    status = Column(String(24), default="pending")  # pending | approved | rejected
    reviewedBy = Column(String(80), nullable=True)
    reviewedAt = Column(String(40), nullable=True)
    createdAt = Column(String(40), default=lambda: utc_now().isoformat())


class CameraSource(Base):
    __tablename__ = "cameras"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(120), nullable=False)
    location = Column(String(120), default="")
    cls = Column(String(64), default="")
    source_type = Column(String(24), default="rtsp")  # webcam | rtsp | http
    stream_url = Column(Text, default="")
    is_active = Column(Boolean, default=True)
    created_at = Column(String(40), default=lambda: utc_now().isoformat())


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    actor_username = Column(String(80), nullable=False)
    actor_role = Column(String(32), nullable=False)
    action = Column(String(80), nullable=False)
    entity_type = Column(String(48), nullable=False)
    entity_id = Column(String(80), default="")
    details = Column(Text, default="")
    created_at = Column(String(40), default=lambda: utc_now().isoformat(), index=True)


class Setting(Base):
    __tablename__ = "settings"

    key = Column(String(100), primary_key=True)
    value = Column(Text, default="")


class WhatsAppLog(Base):
    __tablename__ = "whatsapp_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    student_id = Column(String(64), nullable=True)
    student_name = Column(String(160), default="")
    phone = Column(String(160), default="")
    message = Column(Text, default="")
    status = Column(String(24), default="sent")
    sid = Column(String(120), nullable=True)
    sent_at = Column(String(40), default=lambda: utc_now().isoformat())
    sent_date = Column(String(20), nullable=True, index=True)
    mode = Column(String(32), default="bridge")  # bridge | twilio-sms | email | auto-bridge | manual
    error = Column(Text, nullable=True)
