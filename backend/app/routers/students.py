import datetime
import json
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import AttendanceRecord, Branch, ClassroomClass, Student
from ..security import get_current_user, require_role
from ..services.audit import log_audit

router = APIRouter(prefix="/api", tags=["Students & Academics"])


class StudentPayload(BaseModel):
    id: str
    name: str
    cls: Optional[str] = ""
    section: Optional[str] = ""
    roll: Optional[str] = ""
    branch: Optional[str] = ""
    year: Optional[str] = ""
    email: Optional[str] = ""
    phone: Optional[str] = ""
    parentPhone: Optional[str] = ""
    parentName: Optional[str] = ""
    parentEmail: Optional[str] = ""
    face: Optional[Any] = None
    enrolled: Optional[str] = None


class NameBody(BaseModel):
    name: str


class RenameBody(BaseModel):
    newName: str


def _serialize_student(s: Student) -> dict:
    face_obj = None
    if s.face:
        try:
            face_obj = json.loads(s.face)
        except Exception:
            face_obj = None
    return {
        "id": s.id,
        "name": s.name,
        "cls": s.cls or "",
        "section": s.section or "",
        "roll": s.roll or "",
        "branch": s.branch or "",
        "year": s.year or "",
        "email": s.email or "",
        "phone": s.phone or "",
        "parentPhone": s.parentPhone or "",
        "parentName": s.parentName or "",
        "parentEmail": s.parentEmail or "",
        "face": face_obj,
        "enrolled": s.enrolled,
    }


@router.get("/students")
async def list_students(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    role = current_user.get("role")
    q = select(Student).order_by(Student.name)
    if role in ("student", "parent"):
        sid = current_user.get("student_id")
        if not sid:
            return []
        q = q.where(Student.id == sid)
    rows = (await db.execute(q)).scalars().all()
    return [_serialize_student(s) for s in rows]


@router.post("/students")
async def create_student(
    payload: StudentPayload,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    if await db.get(Student, payload.id):
        raise HTTPException(status_code=409, detail=f"Student ID '{payload.id}' already exists")

    s = Student(
        id=payload.id.strip(),
        name=payload.name.strip(),
        cls=payload.cls or "",
        section=payload.section or "",
        roll=payload.roll or "",
        branch=payload.branch or "",
        year=payload.year or "",
        email=payload.email or "",
        phone=payload.phone or "",
        parentPhone=payload.parentPhone or "",
        parentName=payload.parentName or "",
        parentEmail=payload.parentEmail or "",
        face=json.dumps(payload.face) if payload.face else None,
        enrolled=payload.enrolled or datetime.datetime.utcnow().isoformat(),
    )
    db.add(s)
    await log_audit(db, current_user, "CREATE_STUDENT", "student", s.id, f"Registered {s.name} ({s.cls})")
    await db.commit()
    return {"ok": True, "student": _serialize_student(s)}


@router.post("/students/bulk-import")
async def bulk_import_students(
    items: List[StudentPayload],
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    created = 0
    for item in items:
        if not await db.get(Student, item.id):
            db.add(Student(
                id=item.id.strip(),
                name=item.name.strip(),
                cls=item.cls or "",
                section=item.section or "",
                roll=item.roll or "",
                branch=item.branch or "",
                year=item.year or "",
                email=item.email or "",
                phone=item.phone or "",
                parentPhone=item.parentPhone or "",
                parentName=item.parentName or "",
                parentEmail=item.parentEmail or "",
                face=json.dumps(item.face) if item.face else None,
                enrolled=item.enrolled or datetime.datetime.utcnow().isoformat(),
            ))
            created += 1
    await log_audit(db, current_user, "BULK_IMPORT_STUDENTS", "student", "bulk", f"Imported {created} students")
    await db.commit()
    return {"ok": True, "imported": created}


@router.put("/students/{sid}")
async def update_student(
    sid: str,
    payload: StudentPayload,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    s = await db.get(Student, sid)
    if not s:
        raise HTTPException(status_code=404, detail="Student not found")

    s.name = payload.name.strip()
    s.cls = payload.cls or ""
    s.section = payload.section or ""
    s.roll = payload.roll or ""
    s.branch = payload.branch or ""
    s.year = payload.year or ""
    s.email = payload.email or ""
    s.phone = payload.phone or ""
    s.parentPhone = payload.parentPhone or ""
    s.parentName = payload.parentName or ""
    s.parentEmail = payload.parentEmail or ""
    if payload.face is not None:
        s.face = json.dumps(payload.face)

    await db.execute(
        update(AttendanceRecord)
        .where(AttendanceRecord.studentId == sid)
        .values(name=s.name)
    )
    await log_audit(db, current_user, "UPDATE_STUDENT", "student", sid, f"Updated profile for {s.name}")
    await db.commit()
    return {"ok": True, "student": _serialize_student(s)}


@router.delete("/students/{sid}")
async def delete_student(
    sid: str,
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    s = await db.get(Student, sid)
    if not s:
        raise HTTPException(status_code=404, detail="Student not found")
    await db.execute(delete(AttendanceRecord).where(AttendanceRecord.studentId == sid))
    await db.delete(s)
    await log_audit(db, current_user, "DELETE_STUDENT", "student", sid, f"Deleted student {s.name}")
    await db.commit()
    return {"ok": True}


# ─── Classes & Branches ───────────────────────────────────────
@router.get("/classes", dependencies=[Depends(get_current_user)])
async def list_classes(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ClassroomClass.name).order_by(ClassroomClass.name))).scalars().all()
    return list(rows)


@router.post("/classes")
async def add_class(
    body: NameBody,
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    name = body.name.strip().upper().replace(" ", "")
    if not name:
        raise HTTPException(status_code=400, detail="Class name required")
    if not await db.get(ClassroomClass, name):
        db.add(ClassroomClass(name=name))
        await log_audit(db, current_user, "CREATE_CLASS", "class", name, f"Added class {name}")
        await db.commit()
    return {"ok": True, "name": name}


@router.put("/classes/{old_name}")
async def rename_class(
    old_name: str,
    body: RenameBody,
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    new_name = body.newName.strip().upper().replace(" ", "")
    if not new_name:
        raise HTTPException(status_code=400, detail="New class name required")
    existing = await db.get(ClassroomClass, old_name)
    if existing:
        await db.delete(existing)
    if not await db.get(ClassroomClass, new_name):
        db.add(ClassroomClass(name=new_name))
    await db.execute(update(Student).where(Student.cls == old_name).values(cls=new_name))
    await db.execute(update(AttendanceRecord).where(AttendanceRecord.cls == old_name).values(cls=new_name))
    await log_audit(db, current_user, "RENAME_CLASS", "class", old_name, f"Renamed {old_name} -> {new_name}")
    await db.commit()
    return {"ok": True, "newName": new_name}


@router.delete("/classes/{name}")
async def delete_class(
    name: str,
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    c = await db.get(ClassroomClass, name)
    if c:
        await db.delete(c)
        await log_audit(db, current_user, "DELETE_CLASS", "class", name, f"Deleted class {name}")
        await db.commit()
    return {"ok": True}


@router.get("/branches", dependencies=[Depends(get_current_user)])
async def list_branches(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Branch.name).order_by(Branch.name))).scalars().all()
    return list(rows)


@router.post("/branches")
async def add_branch(
    body: NameBody,
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Branch name required")
    if not await db.get(Branch, name):
        db.add(Branch(name=name))
        await log_audit(db, current_user, "CREATE_BRANCH", "branch", name, f"Added branch {name}")
        await db.commit()
    return {"ok": True, "name": name}


@router.delete("/branches/{name}")
async def delete_branch(
    name: str,
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    b = await db.get(Branch, name)
    if b:
        await db.delete(b)
        await log_audit(db, current_user, "DELETE_BRANCH", "branch", name, f"Deleted branch {name}")
        await db.commit()
    return {"ok": True}
