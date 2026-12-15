"""Initial PostgreSQL & SQLite schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("username", sa.String(80), primary_key=True),
        sa.Column("password", sa.String(255), nullable=False),
        sa.Column("name", sa.String(160), default=""),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("student_id", sa.String(64), nullable=True),
        sa.Column("email", sa.String(160), default=""),
        sa.Column("phone", sa.String(40), default=""),
        sa.Column("created_at", sa.String(40)),
    )
    op.create_table(
        "students",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("cls", sa.String(64), default=""),
        sa.Column("section", sa.String(32), default=""),
        sa.Column("roll", sa.String(32), default=""),
        sa.Column("branch", sa.String(120), default=""),
        sa.Column("year", sa.String(32), default=""),
        sa.Column("email", sa.String(160), default=""),
        sa.Column("phone", sa.String(40), default=""),
        sa.Column("parentPhone", sa.String(40), default=""),
        sa.Column("parentName", sa.String(160), default=""),
        sa.Column("parentEmail", sa.String(160), default=""),
        sa.Column("face", sa.Text(), nullable=True),
        sa.Column("enrolled", sa.String(40)),
    )
    op.create_table("classes", sa.Column("name", sa.String(64), primary_key=True))
    op.create_table("branches", sa.Column("name", sa.String(120), primary_key=True))
    op.create_table(
        "timetable_slots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("cls", sa.String(64), nullable=False),
        sa.Column("subject", sa.String(120), nullable=False),
        sa.Column("teacher_username", sa.String(80), default="teacher"),
        sa.Column("day_of_week", sa.Integer(), nullable=False, default=-1),
        sa.Column("start_time", sa.String(10), nullable=False),
        sa.Column("end_time", sa.String(10), nullable=False),
        sa.Column("late_after_minutes", sa.Integer(), nullable=False, default=15),
        sa.Column("room", sa.String(64), default=""),
    )
    op.create_table(
        "attendance",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("studentId", sa.String(64), sa.ForeignKey("students.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(160), default=""),
        sa.Column("cls", sa.String(64), default=""),
        sa.Column("subject", sa.String(120), default=""),
        sa.Column("timetable_slot_id", sa.Integer(), nullable=True),
        sa.Column("date", sa.String(20), nullable=False),
        sa.Column("time", sa.String(16), default=""),
        sa.Column("confidence", sa.String(16), default="1.00"),
        sa.Column("liveness_score", sa.Float(), default=1.0),
        sa.Column("status", sa.String(24), default="present"),
        sa.Column("method", sa.String(32), default="live"),
        sa.Column("camera_id", sa.String(64), default="webcam"),
    )
    op.create_table(
        "leave_requests",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("student_id", sa.String(64), sa.ForeignKey("students.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_name", sa.String(160), default=""),
        sa.Column("cls", sa.String(64), default=""),
        sa.Column("leave_type", sa.String(24), nullable=False, default="medical"),
        sa.Column("start_date", sa.String(20), nullable=False),
        sa.Column("end_date", sa.String(20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, default="pending"),
        sa.Column("submitted_by", sa.String(80), default=""),
        sa.Column("reviewed_by", sa.String(80), nullable=True),
        sa.Column("review_note", sa.Text(), default=""),
        sa.Column("created_at", sa.String(40)),
        sa.Column("reviewed_at", sa.String(40), nullable=True),
    )
    op.create_table(
        "verification_queue",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("candidateId", sa.String(64), default=""),
        sa.Column("candidateName", sa.String(160), default="Unknown"),
        sa.Column("cls", sa.String(64), default=""),
        sa.Column("subject", sa.String(120), default=""),
        sa.Column("timetable_slot_id", sa.Integer(), nullable=True),
        sa.Column("date", sa.String(20), nullable=False),
        sa.Column("time", sa.String(16), default=""),
        sa.Column("confidence", sa.String(16), default="0.00"),
        sa.Column("liveness_score", sa.Float(), default=0.0),
        sa.Column("snapshot", sa.Text(), nullable=True),
        sa.Column("status", sa.String(24), default="pending"),
        sa.Column("reviewedBy", sa.String(80), nullable=True),
        sa.Column("reviewedAt", sa.String(40), nullable=True),
        sa.Column("createdAt", sa.String(40)),
    )
    op.create_table(
        "cameras",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("location", sa.String(120), default=""),
        sa.Column("cls", sa.String(64), default=""),
        sa.Column("source_type", sa.String(24), default="rtsp"),
        sa.Column("stream_url", sa.Text(), default=""),
        sa.Column("is_active", sa.Boolean(), default=True),
        sa.Column("created_at", sa.String(40)),
    )
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("actor_username", sa.String(80), nullable=False),
        sa.Column("actor_role", sa.String(32), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("entity_type", sa.String(48), nullable=False),
        sa.Column("entity_id", sa.String(80), default=""),
        sa.Column("details", sa.Text(), default=""),
        sa.Column("created_at", sa.String(40)),
    )
    op.create_table(
        "settings",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("value", sa.Text(), default=""),
    )
    op.create_table(
        "whatsapp_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("student_id", sa.String(64), nullable=True),
        sa.Column("student_name", sa.String(160), default=""),
        sa.Column("phone", sa.String(160), default=""),
        sa.Column("message", sa.Text(), default=""),
        sa.Column("status", sa.String(24), default="sent"),
        sa.Column("sid", sa.String(120), nullable=True),
        sa.Column("sent_at", sa.String(40)),
        sa.Column("sent_date", sa.String(20), nullable=True),
        sa.Column("mode", sa.String(32), default="bridge"),
        sa.Column("error", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    for tbl in [
        "whatsapp_log", "settings", "audit_logs", "cameras", "verification_queue",
        "leave_requests", "attendance", "timetable_slots", "branches", "classes",
        "students", "users",
    ]:
        op.drop_table(tbl)
