import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from .config import get_settings
from .database import AsyncSessionLocal, init_db
from .models import AttendanceRecord, Student
from .routers import (
    analytics,
    attendance,
    auth,
    cameras,
    leaves,
    notifications,
    settings_router,
    students,
    timetable,
)
from .security import SlidingWindowRateLimiter
from .services.scheduler import start_scheduler, stop_scheduler

settings = get_settings()
rate_limiter = SlidingWindowRateLimiter(
    limit=settings.RATE_LIMIT_REQUESTS,
    window_sec=settings.RATE_LIMIT_WINDOW_SEC,
)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
FRONTEND_DIST = os.path.join(ROOT_DIR, "frontend", "dist")
LEGACY_HTML = os.path.join(ROOT_DIR, "index.html")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(
    title=settings.APP_NAME,
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path.startswith("/api/"):
        ip = request.client.host if request.client else "unknown"
        if not rate_limiter.is_allowed(ip):
            return JSONResponse(status_code=429, content={"detail": "Too many requests. Please slow down."})
    return await call_next(request)


@app.get("/api/health", tags=["Health"])
async def health():
    async with AsyncSessionLocal() as db:
        stu_cnt = (await db.execute(select(func.count(Student.id)))).scalar() or 0
        att_cnt = (await db.execute(select(func.count(AttendanceRecord.id)))).scalar() or 0
    return {
        "status": "ok",
        "version": "2.0.0",
        "college": settings.COLLEGE_NAME,
        "database": "postgresql" if settings.is_postgres else "sqlite",
        "students": stu_cnt,
        "attendanceRecords": att_cnt,
    }


app.include_router(auth.router)
app.include_router(students.router)
app.include_router(timetable.router)
app.include_router(attendance.router)
app.include_router(leaves.router)
app.include_router(cameras.router)
app.include_router(analytics.router)
app.include_router(notifications.router)
app.include_router(settings_router.router)

# Serve built React production bundle if available (e.g., Docker/Gunicorn)
if os.path.isdir(os.path.join(FRONTEND_DIST, "assets")):
    app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIST, "assets")), name="assets")
if os.path.isdir(os.path.join(FRONTEND_DIST, "models")):
    app.mount("/models", StaticFiles(directory=os.path.join(FRONTEND_DIST, "models")), name="models")


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        return JSONResponse(status_code=404, content={"detail": "API route not found"})
    dist_index = os.path.join(FRONTEND_DIST, "index.html")
    if os.path.exists(dist_index):
        candidate = os.path.join(FRONTEND_DIST, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(dist_index)
    if os.path.exists(LEGACY_HTML):
        return FileResponse(LEGACY_HTML)
    return JSONResponse({"message": "FaceTrack API v2.0 running. Start frontend dev server or build frontend/dist."})
