import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import User
from ..security import create_jwt, get_current_user, hash_password, require_role, verify_password
from ..services.audit import log_audit

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


class LoginPayload(BaseModel):
    username: str
    password: str


class RegisterPayload(BaseModel):
    username: str
    password: str
    name: Optional[str] = ""
    role: str = "teacher"  # admin | teacher | student | parent
    student_id: Optional[str] = None
    email: Optional[str] = ""
    phone: Optional[str] = ""


@router.post("/login")
async def login(payload: LoginPayload, db: AsyncSession = Depends(get_db)):
    uname = payload.username.lower().strip()
    user = await db.get(User, uname)
    if not user or not verify_password(payload.password, user.password):
        raise HTTPException(status_code=401, detail="Invalid username or password")

    token = create_jwt({
        "username": user.username,
        "role": user.role,
        "name": user.name,
        "student_id": user.student_id,
    })
    await log_audit(db, {"username": user.username, "role": user.role}, "LOGIN", "user", user.username, "User logged in")
    await db.commit()
    return {
        "ok": True,
        "token": token,
        "user": {
            "username": user.username,
            "name": user.name,
            "role": user.role,
            "student_id": user.student_id,
            "email": user.email,
        },
    }


@router.get("/me")
async def me(current_user: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    user = await db.get(User, current_user["username"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {
        "username": user.username,
        "name": user.name,
        "role": user.role,
        "student_id": user.student_id,
        "email": user.email,
        "phone": user.phone,
    }


@router.get("/users", dependencies=[Depends(require_role(["admin"]))])
async def list_users(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(User).order_by(User.role, User.username))).scalars().all()
    return [
        {
            "username": u.username,
            "name": u.name,
            "role": u.role,
            "student_id": u.student_id,
            "email": u.email,
            "phone": u.phone,
            "created_at": u.created_at,
        }
        for u in rows
    ]


@router.post("/register")
async def register(
    payload: RegisterPayload,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role(["admin"])),
):
    uname = payload.username.lower().strip()
    if not uname or len(payload.password) < 4:
        raise HTTPException(status_code=400, detail="Valid username and password (>=4 chars) required")
    if payload.role not in ("admin", "teacher", "student", "parent"):
        raise HTTPException(status_code=400, detail="Role must be admin, teacher, student, or parent")
    if await db.get(User, uname):
        raise HTTPException(status_code=409, detail="Username already exists")

    user = User(
        username=uname,
        password=hash_password(payload.password),
        name=payload.name or uname,
        role=payload.role,
        student_id=payload.student_id,
        email=payload.email or "",
        phone=payload.phone or "",
        created_at=datetime.datetime.utcnow().isoformat(),
    )
    db.add(user)
    await log_audit(db, current_user, "REGISTER_USER", "user", uname, f"Created {payload.role} account")
    await db.commit()
    return {"ok": True, "username": uname, "role": payload.role}
