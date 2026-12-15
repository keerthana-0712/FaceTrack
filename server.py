"""
FaceTrack Backend Server
========================
FastAPI + SQLite backend for the FaceTrack attendance system.
Run with: uvicorn server:app --reload --port 8000

Database file: facetrack.db  (SQLite, created automatically in this folder)
"""

from fastapi import FastAPI, HTTPException, Query, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from contextlib import asynccontextmanager
from pydantic import BaseModel
from typing import Optional, List, Any, Dict
import sqlite3, json, csv, io, os, datetime, time, hashlib, hmac, base64, random, asyncio, requests

# ─────────────────────────────────────────
# App & CORS setup
# ─────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_auto_notify_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

app = FastAPI(title="FaceTrack API", version="1.0.0", lifespan=lifespan)

# Restrict CORS for production, load from ALLOWED_ORIGINS env variable
allowed_origins_raw = os.getenv("ALLOWED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000,http://localhost:3000")
ALLOWED_ORIGINS = [o.strip() for o in allowed_origins_raw.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve the frontend HTML from the same folder
FRONTEND_FILE = os.path.join(os.path.dirname(__file__), "index.html")

# ─────────────────────────────────────────
# DATABASE SETUP  (SQLite)
# ─────────────────────────────────────────
DB_PATH = os.path.join(os.path.dirname(__file__), "facetrack.db")

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# ─────────────────────────────────────────
# Password Hashing & JWT Utils (Pure Python)
# ─────────────────────────────────────────
SECRET_KEY = os.getenv("JWT_SECRET_KEY", "super-secret-facetrack-key-12345!")

def hash_password(password: str) -> str:
    salt = os.urandom(16)
    rounds = 100000
    key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, rounds)
    return f"pbkdf2_sha256${rounds}${salt.hex()}${key.hex()}"

def verify_password(password: str, hashed: str) -> bool:
    try:
        parts = hashed.split('$')
        if len(parts) != 4 or parts[0] != 'pbkdf2_sha256':
            return False
        rounds = int(parts[1])
        salt = bytes.fromhex(parts[2])
        key = bytes.fromhex(parts[3])
        new_key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, rounds)
        return hmac.compare_digest(key, new_key)
    except Exception:
        return False

def base64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('utf-8')

def base64url_decode(data: str) -> bytes:
    padding = '=' * (4 - len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)

def create_jwt(payload: dict, secret: str = SECRET_KEY) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    header_b64 = base64url_encode(json.dumps(header).encode('utf-8'))
    payload_b64 = base64url_encode(json.dumps(payload).encode('utf-8'))
    signature_input = f"{header_b64}.{payload_b64}".encode('utf-8')
    signature = hmac.new(secret.encode('utf-8'), signature_input, hashlib.sha256).digest()
    signature_b64 = base64url_encode(signature)
    return f"{header_b64}.{payload_b64}.{signature_b64}"

def verify_jwt(token: str, secret: str = SECRET_KEY) -> dict:
    try:
        parts = token.split('.')
        if len(parts) != 3:
            return None
        header_b64, payload_b64, signature_b64 = parts
        signature_input = f"{header_b64}.{payload_b64}".encode('utf-8')
        expected_signature = hmac.new(secret.encode('utf-8'), signature_input, hashlib.sha256).digest()
        if not hmac.compare_digest(base64url_decode(signature_b64), expected_signature):
            return None
        payload = json.loads(base64url_decode(payload_b64).decode('utf-8'))
        if "exp" in payload and payload["exp"] < datetime.datetime.utcnow().timestamp():
            return None
        return payload
    except Exception:
        return None

# ─────────────────────────────────────────
# Security Dependencies
# ─────────────────────────────────────────
security_scheme = HTTPBearer(auto_error=False)

def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    token: Optional[str] = Query(None)
) -> dict:
    tok = None
    if credentials:
        tok = credentials.credentials
    elif token:
        tok = token
    
    if not tok:
        raise HTTPException(status_code=401, detail="Missing authorization token")
        
    payload = verify_jwt(tok, SECRET_KEY)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return payload

def require_role(roles: List[str]):
    def role_checker(current_user: dict = Depends(get_current_user)):
        if current_user.get("role") not in roles:
            raise HTTPException(status_code=403, detail="Permission denied")
        return current_user
    return role_checker

# ─────────────────────────────────────────
# Rate Limiting (In-Memory Sliding Window)
# ─────────────────────────────────────────
class RateLimiter:
    def __init__(self, limit: int, window: int):
        self.limit = limit
        self.window = window
        self.requests = {}

    def is_allowed(self, ip: str) -> bool:
        now = time.time()
        # 1% chance clean up other IPs
        if random.random() < 0.01:
            for k in list(self.requests.keys()):
                self.requests[k] = [t for t in self.requests[k] if now - t < self.window]
                if not self.requests[k]:
                    del self.requests[k]

        if ip not in self.requests:
            self.requests[ip] = []
        self.requests[ip] = [t for t in self.requests[ip] if now - t < self.window]
        
        if len(self.requests[ip]) >= self.limit:
            return False
            
        self.requests[ip].append(now)
        return True

api_limiter = RateLimiter(limit=100, window=60) # 100 requests per minute

@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path.startswith("/api/") and not request.url.path.startswith("/api/health"):
        client_ip = request.client.host if request.client else "unknown"
        if not api_limiter.is_allowed(client_ip):
            return JSONResponse(
                status_code=429,
                content={"error": "Too many requests. Please try again later."}
            )
    return await call_next(request)

# ─────────────────────────────────────────
# DB INITIALIZATION
# ─────────────────────────────────────────
def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS students (
            id          TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            cls         TEXT,
            section     TEXT,
            roll        TEXT,
            branch      TEXT,
            year        TEXT,
            email       TEXT,
            phone       TEXT,
            parentPhone TEXT,
            parentName  TEXT,
            face        TEXT,          -- JSON blob: {descriptor, photoDataUrl}
            enrolled    TEXT
        );

        CREATE TABLE IF NOT EXISTS attendance (
            rowid       INTEGER PRIMARY KEY AUTOINCREMENT,
            studentId   TEXT NOT NULL,
            name        TEXT,
            cls         TEXT,
            date        TEXT NOT NULL,
            time        TEXT,
            confidence  TEXT,
            status      TEXT DEFAULT 'present',
            method      TEXT,
            FOREIGN KEY (studentId) REFERENCES students(id)
        );

        CREATE TABLE IF NOT EXISTS classes (
            name TEXT PRIMARY KEY
        );

        CREATE TABLE IF NOT EXISTS branches (
            name TEXT PRIMARY KEY
        );

        CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT
        );

        CREATE TABLE IF NOT EXISTS whatsapp_log (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id   TEXT,
            student_name TEXT,
            phone        TEXT,
            message      TEXT,
            status       TEXT,
            sid          TEXT,
            sent_at      TEXT,
            sent_date    TEXT,
            mode         TEXT,
            error        TEXT
        );

        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            password TEXT NOT NULL,
            name     TEXT,
            role     TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS verification_queue (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            candidateId     TEXT,
            candidateName   TEXT,
            cls             TEXT,
            date            TEXT NOT NULL,
            time            TEXT,
            confidence      TEXT,
            snapshot        TEXT,
            status          TEXT DEFAULT 'pending',
            reviewedBy      TEXT,
            reviewedAt      TEXT,
            createdAt       TEXT
        );
    """)
    # Safe column migrations for existing whatsapp_log tables
    existing_cols = {r[1] for r in c.execute("PRAGMA table_info(whatsapp_log)").fetchall()}
    for col, col_type in [("sent_date", "TEXT"), ("mode", "TEXT"), ("error", "TEXT")]:
        if col not in existing_cols:
            c.execute(f"ALTER TABLE whatsapp_log ADD COLUMN {col} {col_type}")
    # Seed default classes / branches if empty
    if not c.execute("SELECT 1 FROM classes LIMIT 1").fetchone():
        for cls in ['CS301','CS302','EC301','ME201']:
            c.execute("INSERT OR IGNORE INTO classes VALUES (?)", (cls,))
    if not c.execute("SELECT 1 FROM branches LIMIT 1").fetchone():
        for b in [
            'Computer Science Engineering','Information Technology',
            'Artificial Intelligence & ML','Data Science','Cyber Security',
            'Electronics & Communication Engineering','Electrical Engineering',
            'Mechanical Engineering','Civil Engineering','Chemical Engineering',
            'Biotechnology','Aeronautical Engineering','MBA','MCA','Other'
        ]:
            c.execute("INSERT OR IGNORE INTO branches VALUES (?)", (b,))
            
    # Seed default admin/teacher if no users exist
    if not c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        c.execute(
            "INSERT INTO users VALUES (?,?,?,?)",
            ("admin", hash_password("admin123"), "System Administrator", "admin")
        )
        c.execute(
            "INSERT INTO users VALUES (?,?,?,?)",
            ("teacher", hash_password("teacher123"), "Class Teacher", "teacher")
        )

    # Seed mock students if table is empty
    if not c.execute("SELECT 1 FROM students LIMIT 1").fetchone():
        mock_students = [
            ("STU001", "Arjun Sharma", "CS301", "A", "01", "Computer Science Engineering", "3rd Year", "arjun@example.com", "+919876543210", "+919876543210", "Mr. Raj Sharma", None, datetime.datetime.utcnow().isoformat()),
            ("STU002", "Priya Patel", "CS301", "A", "02", "Computer Science Engineering", "3rd Year", "priya@example.com", "+919876543211", "+919876543211", "Mrs. Sunita Patel", None, datetime.datetime.utcnow().isoformat()),
            ("STU003", "Ravi Kumar", "CS302", "B", "01", "Computer Science Engineering", "3rd Year", "ravi@example.com", "+919876543212", "+919876543212", "Mr. Suresh Kumar", None, datetime.datetime.utcnow().isoformat()),
            ("STU004", "Sneha Reddy", "CS302", "B", "02", "Computer Science Engineering", "3rd Year", "sneha@example.com", "+919876543213", "+919876543213", "Mr. Venkat Reddy", None, datetime.datetime.utcnow().isoformat()),
            ("STU005", "Aditya Singh", "EC301", "A", "01", "Electronics & Communication Engineering", "3rd Year", "aditya@example.com", "+919876543214", "+919876543214", "Mr. Harpal Singh", None, datetime.datetime.utcnow().isoformat())
        ]
        c.executemany("""
            INSERT INTO students (id, name, cls, section, roll, branch, year, email, phone, parentPhone, parentName, face, enrolled)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, mock_students)

    # Seed mock attendance if table is empty
    if not c.execute("SELECT 1 FROM attendance LIMIT 1").fetchone():
        rows = c.execute("SELECT id, name, cls FROM students").fetchall()
        if rows:
            today = datetime.date.today()
            mock_attendance = []
            for i in range(1, 11): # past 10 days
                d = today - datetime.timedelta(days=i)
                date_str = d.strftime("%Y-%m-%d")
                for r in rows:
                    if random.random() < 0.85: # 85% attendance
                        h = random.randint(8, 9)
                        m = random.randint(0, 59)
                        time_str = f"{h:02d}:{m:02d}"
                        conf = f"{random.uniform(0.75, 0.99):.2f}"
                        mock_attendance.append((
                            r["id"], r["name"], r["cls"], date_str, time_str, conf, "present", "demo"
                        ))
            c.executemany("""
                INSERT INTO attendance (studentId, name, cls, date, time, confidence, status, method)
                VALUES (?,?,?,?,?,?,?,?)
            """, mock_attendance)

    conn.commit()
    conn.close()

init_db()

# ─────────────────────────────────────────
# PYDANTIC MODELS
# ─────────────────────────────────────────
class LoginPayload(BaseModel):
    username: str
    password: str

class RegisterPayload(BaseModel):
    username: str
    password: str
    name: Optional[str] = ""
    role: str # 'admin' or 'teacher'

class Student(BaseModel):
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
    face: Optional[Any] = None
    enrolled: Optional[str] = None

class AttendanceRecord(BaseModel):
    studentId: str
    name: Optional[str] = ""
    cls: Optional[str] = ""
    date: str
    time: Optional[str] = ""
    confidence: Optional[str] = "1.00"
    status: Optional[str] = "present"
    method: Optional[str] = "manual"

class BulkAttendance(BaseModel):
    records: List[AttendanceRecord]

class SettingItem(BaseModel):
    key: str
    value: str

class NameBody(BaseModel):
    name: str

class RenameBody(BaseModel):
    newName: str

class SyncPayload(BaseModel):
    students: Optional[List[Any]] = []
    attendance: Optional[List[Any]] = []
    classes: Optional[List[str]] = []
    branches: Optional[List[str]] = []
    collegeName: Optional[str] = None

class ManualAttendancePayload(BaseModel):
    studentId: str
    date: str
    cls: Optional[str] = ""
    status: str  # 'present' or 'absent'
    time: Optional[str] = ""

class VerificationCreatePayload(BaseModel):
    candidateId: Optional[str] = ""
    candidateName: Optional[str] = "Unknown"
    cls: Optional[str] = ""
    date: str
    time: Optional[str] = ""
    confidence: Optional[str] = "0.00"
    snapshot: Optional[str] = None

class VerificationResolvePayload(BaseModel):
    action: str  # 'approve' or 'reject'
    studentId: Optional[str] = None
    cls: Optional[str] = None


# ─────────────────────────────────────────
# HEALTH CHECK
# ─────────────────────────────────────────
@app.get("/api/health")
def health():
    conn = get_conn()
    stu_count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    att_count = conn.execute("SELECT COUNT(*) FROM attendance").fetchone()[0]
    conn.close()
    return {
        "status": "ok",
        "version": "1.0.0",
        "students": stu_count,
        "attendanceRecords": att_count,
        "db": DB_PATH,
        "time": datetime.datetime.utcnow().isoformat()
    }

# ─────────────────────────────────────────
# AUTHENTICATION ENDPOINTS
# ─────────────────────────────────────────
@app.post("/api/auth/login")
def login(payload: LoginPayload):
    conn = get_conn()
    user = conn.execute("SELECT * FROM users WHERE username=?", (payload.username.lower().strip(),)).fetchone()
    conn.close()
    if not user or not verify_password(payload.password, user["password"]):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    
    # Generate token expiring in 1 day
    exp = (datetime.datetime.utcnow() + datetime.timedelta(days=1)).timestamp()
    token_data = {
        "sub": user["username"],
        "role": user["role"],
        "name": user["name"],
        "exp": exp
    }
    token = create_jwt(token_data)
    return {
        "token": token,
        "user": {
            "username": user["username"],
            "name": user["name"],
            "role": user["role"]
        }
    }

@app.post("/api/auth/register")
def register(payload: RegisterPayload, authorization: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme)):
    conn = get_conn()
    # Check if users table is empty (to allow bootstrap of first admin)
    user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count > 0:
        # If not empty, require active admin session
        if not authorization:
            conn.close()
            raise HTTPException(status_code=401, detail="Authentication required")
        current_user_payload = verify_jwt(authorization.credentials)
        if not current_user_payload or current_user_payload.get("role") != "admin":
            conn.close()
            raise HTTPException(status_code=403, detail="Only Admins can register new users")
            
    username = payload.username.lower().strip()
    if not username or len(username) < 3:
        conn.close()
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters")
    if len(payload.password) < 6:
        conn.close()
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    if payload.role not in ["admin", "teacher"]:
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid role")
        
    # Check if user already exists
    exists = conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone()
    if exists:
        conn.close()
        raise HTTPException(status_code=409, detail=f"Username '{username}' already exists")
        
    hashed_pwd = hash_password(payload.password)
    conn.execute("INSERT INTO users (username, password, name, role) VALUES (?,?,?,?)",
                 (username, hashed_pwd, payload.name or username.capitalize(), payload.role))
    conn.commit()
    conn.close()
    return {"ok": True, "message": f"User {username} registered successfully as {payload.role}"}

# ─────────────────────────────────────────
# SERVE FRONTEND
# ─────────────────────────────────────────
@app.get("/")
def serve_frontend():
    if os.path.exists(FRONTEND_FILE):
        return FileResponse(FRONTEND_FILE, media_type="text/html")
    return {"error": "index.html not found. Place facetrack frontend as index.html next to server.py"}


# ─────────────────────────────────────────
# FULL DB SNAPSHOT  (used by frontend on load)
# ─────────────────────────────────────────
@app.get("/api/db", dependencies=[Depends(require_role(["admin", "teacher"]))])
def get_full_db():
    conn = get_conn()
    c = conn.cursor()

    students = []
    for row in c.execute("SELECT * FROM students"):
        s = dict(row)
        s['face'] = json.loads(s['face']) if s['face'] else None
        students.append(s)

    attendance = [dict(r) for r in c.execute(
        "SELECT studentId,name,cls,date,time,confidence,status,method FROM attendance ORDER BY date,time"
    )]

    classes  = [r['name'] for r in c.execute("SELECT name FROM classes ORDER BY name")]
    branches = [r['name'] for r in c.execute("SELECT name FROM branches ORDER BY name")]
    settings = {r['key']: r['value'] for r in c.execute("SELECT key,value FROM settings")}
    verifications = [dict(r) for r in c.execute(
        "SELECT * FROM verification_queue ORDER BY id DESC LIMIT 100"
    )]

    conn.close()
    return {
        "students":      students,
        "attendance":    attendance,
        "classes":       classes,
        "branches":      branches,
        "settings":      settings,
        "verifications": verifications
    }


# ─────────────────────────────────────────
# STUDENTS
# ─────────────────────────────────────────
@app.get("/api/students", dependencies=[Depends(require_role(["admin", "teacher"]))])
def list_students():
    conn = get_conn()
    rows = [dict(r) for r in conn.execute("SELECT * FROM students ORDER BY name")]
    conn.close()
    for s in rows:
        s['face'] = json.loads(s['face']) if s['face'] else None
    return rows

@app.post("/api/students", dependencies=[Depends(require_role(["admin", "teacher"]))])
def add_student(s: Student):
    conn = get_conn()
    try:
        conn.execute("""
            INSERT INTO students
                (id,name,cls,section,roll,branch,year,email,phone,parentPhone,parentName,face,enrolled)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            s.id, s.name, s.cls, s.section, s.roll,
            s.branch, s.year, s.email, s.phone,
            s.parentPhone, s.parentName,
            json.dumps(s.face) if s.face else None,
            s.enrolled or datetime.datetime.utcnow().isoformat()
        ))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        raise HTTPException(409, f"Student ID '{s.id}' already exists")
    conn.close()
    return {"ok": True}

@app.put("/api/students/{sid}", dependencies=[Depends(require_role(["admin", "teacher"]))])
def update_student(sid: str, s: Student):
    conn = get_conn()
    conn.execute("""
        UPDATE students SET
            name=?,cls=?,section=?,roll=?,branch=?,year=?,email=?,phone=?,
            parentPhone=?,parentName=?,face=?
        WHERE id=?
    """, (
        s.name, s.cls, s.section, s.roll,
        s.branch, s.year, s.email, s.phone,
        s.parentPhone, s.parentName,
        json.dumps(s.face) if s.face else None,
        sid
    ))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.delete("/api/students/{sid}", dependencies=[Depends(require_role(["admin"]))])
def delete_student(sid: str):
    conn = get_conn()
    conn.execute("DELETE FROM students WHERE id=?", (sid,))
    conn.execute("DELETE FROM attendance WHERE studentId=?", (sid,))
    conn.commit()
    conn.close()
    return {"ok": True}


# ─────────────────────────────────────────
# ATTENDANCE
# ─────────────────────────────────────────
@app.get("/api/attendance", dependencies=[Depends(require_role(["admin", "teacher"]))])
def list_attendance(date: Optional[str] = None, cls: Optional[str] = None):
    conn = get_conn()
    q = "SELECT * FROM attendance WHERE 1=1"
    params = []
    if date: q += " AND date=?"; params.append(date)
    if cls:  q += " AND cls=?";  params.append(cls)
    q += " ORDER BY date DESC, time DESC"
    rows = [dict(r) for r in conn.execute(q, params)]
    conn.close()
    return rows

@app.post("/api/attendance", dependencies=[Depends(require_role(["admin", "teacher"]))])
def mark_attendance(rec: AttendanceRecord):
    conn = get_conn()
    exists = conn.execute(
        "SELECT 1 FROM attendance WHERE studentId=? AND date=?",
        (rec.studentId, rec.date)
    ).fetchone()
    if exists:
        conn.close()
        return {"ok": True, "duplicate": True}
    conn.execute("""
        INSERT INTO attendance (studentId,name,cls,date,time,confidence,status,method)
        VALUES (?,?,?,?,?,?,?,?)
    """, (rec.studentId, rec.name, rec.cls, rec.date, rec.time,
          rec.confidence, rec.status, rec.method))
    conn.commit()
    conn.close()
    return {"ok": True, "duplicate": False}

@app.post("/api/attendance/bulk", dependencies=[Depends(require_role(["admin", "teacher"]))])
def bulk_mark(payload: BulkAttendance):
    conn = get_conn()
    inserted = 0
    for rec in payload.records:
        exists = conn.execute(
            "SELECT 1 FROM attendance WHERE studentId=? AND date=?",
            (rec.studentId, rec.date)
        ).fetchone()
        if not exists:
            conn.execute("""
                INSERT INTO attendance (studentId,name,cls,date,time,confidence,status,method)
                VALUES (?,?,?,?,?,?,?,?)
            """, (rec.studentId, rec.name, rec.cls, rec.date, rec.time,
                  rec.confidence, rec.status, rec.method))
            inserted += 1
    conn.commit()
    conn.close()
    return {"ok": True, "inserted": inserted}

# DELETE today's attendance (called by frontend)
@app.delete("/api/attendance/today", dependencies=[Depends(require_role(["admin"]))])
def clear_today_attendance():
    today = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    conn = get_conn()
    result = conn.execute("DELETE FROM attendance WHERE date=?", (today,))
    conn.commit()
    conn.close()
    return {"ok": True, "deleted": result.rowcount}

@app.delete("/api/attendance", dependencies=[Depends(require_role(["admin"]))])
def clear_attendance(date: Optional[str] = None):
    conn = get_conn()
    if date:
        conn.execute("DELETE FROM attendance WHERE date=?", (date,))
    else:
        conn.execute("DELETE FROM attendance")
    conn.commit()
    conn.close()
    return {"ok": True}

# ─────────────────────────────────────────
# MANUAL VERIFICATION & ROLL-CALL
# ─────────────────────────────────────────
@app.post("/api/attendance/manual", dependencies=[Depends(require_role(["admin", "teacher"]))])
def manual_mark_attendance(payload: ManualAttendancePayload):
    """Manually mark a student present or absent (removes record) for a given date."""
    status_val = (payload.status or "").strip().lower()
    if status_val not in ("present", "absent"):
        raise HTTPException(400, "status must be 'present' or 'absent'")

    conn = get_conn()
    student = conn.execute("SELECT * FROM students WHERE id=?", (payload.studentId,)).fetchone()
    if not student:
        conn.close()
        raise HTTPException(404, f"Student '{payload.studentId}' not found")

    if status_val == "absent":
        cur = conn.execute(
            "DELETE FROM attendance WHERE studentId=? AND date=?",
            (payload.studentId, payload.date)
        )
        conn.commit()
        conn.close()
        return {"ok": True, "status": "absent", "deleted": cur.rowcount}

    cls = payload.cls or student["cls"] or "General"
    time_str = payload.time or datetime.datetime.now().strftime("%H:%M")
    existing = conn.execute(
        "SELECT rowid FROM attendance WHERE studentId=? AND date=?",
        (payload.studentId, payload.date)
    ).fetchone()
    if existing:
        conn.execute("""
            UPDATE attendance
            SET name=?, cls=?, time=?, confidence=?, status='present', method='manual'
            WHERE studentId=? AND date=?
        """, (student["name"], cls, time_str, "1.00", payload.studentId, payload.date))
    else:
        conn.execute("""
            INSERT INTO attendance (studentId,name,cls,date,time,confidence,status,method)
            VALUES (?,?,?,?,?,?,?,?)
        """, (payload.studentId, student["name"], cls, payload.date, time_str, "1.00", "present", "manual"))
    conn.commit()
    conn.close()
    return {
        "ok": True,
        "status": "present",
        "record": {
            "studentId": payload.studentId,
            "name": student["name"],
            "cls": cls,
            "date": payload.date,
            "time": time_str,
            "confidence": "1.00",
            "status": "present",
            "method": "manual",
        }
    }

@app.get("/api/verifications", dependencies=[Depends(require_role(["admin", "teacher"]))])
def list_verifications(status: Optional[str] = "pending"):
    conn = get_conn()
    if status and status != "all":
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM verification_queue WHERE status=? ORDER BY id DESC LIMIT 100",
            (status,)
        )]
    else:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM verification_queue ORDER BY id DESC LIMIT 100"
        )]
    conn.close()
    return rows

@app.post("/api/verifications", dependencies=[Depends(require_role(["admin", "teacher"]))])
def create_verification(payload: VerificationCreatePayload):
    conn = get_conn()
    now_iso = datetime.datetime.utcnow().isoformat()
    time_str = payload.time or datetime.datetime.now().strftime("%H:%M")
    cur = conn.execute("""
        INSERT INTO verification_queue
            (candidateId, candidateName, cls, date, time, confidence, snapshot, status, createdAt)
        VALUES (?,?,?,?,?,?,?,'pending',?)
    """, (
        payload.candidateId or "",
        payload.candidateName or "Unknown",
        payload.cls or "",
        payload.date,
        time_str,
        payload.confidence or "0.00",
        payload.snapshot,
        now_iso
    ))
    vid = cur.lastrowid
    conn.commit()
    row = dict(conn.execute("SELECT * FROM verification_queue WHERE id=?", (vid,)).fetchone())
    conn.close()
    return {"ok": True, "item": row}

@app.post("/api/verifications/{vid}/resolve")
def resolve_verification(
    vid: int,
    payload: VerificationResolvePayload,
    current_user: dict = Depends(require_role(["admin", "teacher"]))
):
    action = (payload.action or "").strip().lower()
    if action not in ("approve", "reject"):
        raise HTTPException(400, "action must be 'approve' or 'reject'")

    conn = get_conn()
    item = conn.execute("SELECT * FROM verification_queue WHERE id=?", (vid,)).fetchone()
    if not item:
        conn.close()
        raise HTTPException(404, "Verification item not found")

    now_iso = datetime.datetime.utcnow().isoformat()
    reviewer = current_user.get("username", "staff")

    if action == "reject":
        conn.execute("""
            UPDATE verification_queue
            SET status='rejected', reviewedBy=?, reviewedAt=?
            WHERE id=?
        """, (reviewer, now_iso, vid))
        conn.commit()
        conn.close()
        return {"ok": True, "status": "rejected"}

    target_id = (payload.studentId or item["candidateId"] or "").strip()
    if not target_id:
        conn.close()
        raise HTTPException(400, "Select a student to approve verification")

    student = conn.execute("SELECT * FROM students WHERE id=?", (target_id,)).fetchone()
    if not student:
        conn.close()
        raise HTTPException(404, f"Student '{target_id}' not found")

    cls = payload.cls or item["cls"] or student["cls"] or "General"
    time_str = item["time"] or datetime.datetime.now().strftime("%H:%M")
    conf_val = item["confidence"] or "1.00"

    existing = conn.execute(
        "SELECT rowid FROM attendance WHERE studentId=? AND date=?",
        (target_id, item["date"])
    ).fetchone()
    if existing:
        conn.execute("""
            UPDATE attendance
            SET name=?, cls=?, time=?, confidence=?, status='present', method='verified'
            WHERE studentId=? AND date=?
        """, (student["name"], cls, time_str, conf_val, target_id, item["date"]))
    else:
        conn.execute("""
            INSERT INTO attendance (studentId,name,cls,date,time,confidence,status,method)
            VALUES (?,?,?,?,?,?,?,?)
        """, (target_id, student["name"], cls, item["date"], time_str, conf_val, "present", "verified"))

    conn.execute("""
        UPDATE verification_queue
        SET status='approved', candidateId=?, candidateName=?, reviewedBy=?, reviewedAt=?
        WHERE id=?
    """, (target_id, student["name"], reviewer, now_iso, vid))
    conn.commit()
    conn.close()
    return {
        "ok": True,
        "status": "approved",
        "record": {
            "studentId": target_id,
            "name": student["name"],
            "cls": cls,
            "date": item["date"],
            "time": time_str,
            "confidence": conf_val,
            "status": "present",
            "method": "verified",
        }
    }

@app.delete("/api/verifications", dependencies=[Depends(require_role(["admin"]))])
def clear_verifications(status: Optional[str] = None):
    conn = get_conn()
    if status:
        conn.execute("DELETE FROM verification_queue WHERE status=?", (status,))
    else:
        conn.execute("DELETE FROM verification_queue")
    conn.commit()
    conn.close()
    return {"ok": True}


# ─────────────────────────────────────────
# CLASSES  — matches frontend API shape:
#   GET    /api/classes
#   POST   /api/classes          body: { name }
#   PUT    /api/classes/:name    body: { newName }
#   DELETE /api/classes/:name
# ─────────────────────────────────────────
@app.get("/api/classes", dependencies=[Depends(require_role(["admin", "teacher"]))])
def list_classes():
    conn = get_conn()
    rows = [r['name'] for r in conn.execute("SELECT name FROM classes ORDER BY name")]
    conn.close()
    return rows

@app.post("/api/classes", dependencies=[Depends(require_role(["admin"]))])
def add_class(body: NameBody):
    name = body.name.strip().upper().replace(" ", "")
    conn = get_conn()
    try:
        conn.execute("INSERT INTO classes VALUES (?)", (name,))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        raise HTTPException(409, "Class already exists")
    conn.close()
    return {"ok": True, "name": name}

@app.put("/api/classes/{old_name}", dependencies=[Depends(require_role(["admin"]))])
def rename_class(old_name: str, body: RenameBody):
    new_name = body.newName.strip().upper().replace(" ", "")
    conn = get_conn()
    conn.execute("INSERT OR IGNORE INTO classes VALUES (?)", (new_name,))
    conn.execute("UPDATE students SET cls=? WHERE cls=?", (new_name, old_name))
    conn.execute("UPDATE attendance SET cls=? WHERE cls=?", (new_name, old_name))
    conn.execute("DELETE FROM classes WHERE name=?", (old_name,))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.delete("/api/classes/{name}", dependencies=[Depends(require_role(["admin"]))])
def delete_class(name: str):
    conn = get_conn()
    conn.execute("DELETE FROM classes WHERE name=?", (name,))
    conn.commit()
    conn.close()
    return {"ok": True}


# ─────────────────────────────────────────
# BRANCHES  — matches frontend API shape:
#   GET    /api/branches
#   POST   /api/branches         body: { name }
#   DELETE /api/branches/:name
# ─────────────────────────────────────────
@app.get("/api/branches", dependencies=[Depends(require_role(["admin", "teacher"]))])
def list_branches():
    conn = get_conn()
    rows = [r['name'] for r in conn.execute("SELECT name FROM branches ORDER BY name")]
    conn.close()
    return rows

@app.post("/api/branches", dependencies=[Depends(require_role(["admin"]))])
def add_branch(body: NameBody):
    conn = get_conn()
    try:
        conn.execute("INSERT INTO branches VALUES (?)", (body.name.strip(),))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        raise HTTPException(409, "Branch already exists")
    conn.close()
    return {"ok": True}

@app.delete("/api/branches/{name}", dependencies=[Depends(require_role(["admin"]))])
def delete_branch(name: str):
    conn = get_conn()
    conn.execute("DELETE FROM branches WHERE name=?", (name,))
    conn.commit()
    conn.close()
    return {"ok": True}


# ─────────────────────────────────────────
# SETTINGS  — matches frontend API shape:
#   GET  /api/settings
#   PUT  /api/settings   body: { key: value, ... }  (dict of any keys)
#   POST /api/settings   body: { key, value }        (single item)
# ─────────────────────────────────────────
@app.get("/api/settings", dependencies=[Depends(require_role(["admin", "teacher"]))])
def get_settings():
    conn = get_conn()
    rows = {r['key']: r['value'] for r in conn.execute("SELECT key,value FROM settings")}
    conn.close()
    return rows

@app.put("/api/settings", dependencies=[Depends(require_role(["admin"]))])
def save_settings_bulk(data: Dict[str, Any]):
    conn = get_conn()
    for k, v in data.items():
        conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)", (k, str(v)))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/api/settings", dependencies=[Depends(require_role(["admin"]))])
def save_setting(item: SettingItem):
    conn = get_conn()
    conn.execute("INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)", (item.key, item.value))
    conn.commit()
    conn.close()
    return {"ok": True}


# ─────────────────────────────────────────
# SYNC  — one-shot push from frontend localStorage
# ─────────────────────────────────────────
@app.post("/api/sync", dependencies=[Depends(require_role(["admin"]))])
def sync_all(payload: SyncPayload):
    conn = get_conn()
    try:
        # Students
        for s in (payload.students or []):
            conn.execute("""
                INSERT OR REPLACE INTO students
                    (id,name,cls,section,roll,branch,year,email,phone,parentPhone,parentName,face,enrolled)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                s.get('id'), s.get('name',''), s.get('cls',''), s.get('section',''),
                s.get('roll',''), s.get('branch',''), s.get('year',''),
                s.get('email',''), s.get('phone',''),
                s.get('parentPhone',''), s.get('parentName',''),
                json.dumps(s['face']) if s.get('face') else None,
                s.get('enrolled', datetime.datetime.utcnow().isoformat())
            ))

        # Attendance
        for a in (payload.attendance or []):
            exists = conn.execute(
                "SELECT 1 FROM attendance WHERE studentId=? AND date=?",
                (a.get('studentId'), a.get('date'))
            ).fetchone()
            if not exists:
                conn.execute("""
                    INSERT INTO attendance (studentId,name,cls,date,time,confidence,status,method)
                    VALUES (?,?,?,?,?,?,?,?)
                """, (
                    a.get('studentId'), a.get('name',''), a.get('cls',''),
                    a.get('date'), a.get('time',''), a.get('confidence',''),
                    a.get('status','present'), a.get('method','face')
                ))

        # Classes
        for c in (payload.classes or []):
            conn.execute("INSERT OR IGNORE INTO classes VALUES (?)", (c,))

        # Branches
        for b in (payload.branches or []):
            conn.execute("INSERT OR IGNORE INTO branches VALUES (?)", (b,))

        # College name
        if payload.collegeName:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key,value) VALUES (?,?)",
                ('college_name', payload.collegeName)
            )

        conn.commit()
        stu_count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
        att_count = conn.execute("SELECT COUNT(*) FROM attendance").fetchone()[0]
        conn.close()
        return {
            "success": True,
            "message": f"Sync complete — {stu_count} students, {att_count} attendance records in DB"
        }
    except Exception as e:
        conn.close()
        raise HTTPException(500, str(e))


# ─────────────────────────────────────────
# NOTIFY (WhatsApp Web Bridge + Auto-Scheduler + wa.me fallback)
# ─────────────────────────────────────────
WA_BRIDGE_URL    = os.getenv("WA_BRIDGE_URL", "http://127.0.0.1:3001").rstrip("/")
WA_BRIDGE_SECRET = os.getenv("WA_BRIDGE_SECRET", "")
TWILIO_SID       = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_TOKEN     = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM      = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")

_auto_notify_lock = asyncio.Lock()

def format_phone(phone: str) -> str:
    """Strip spaces/dashes/brackets, ensure starts with country code (default +91 India)."""
    import re
    cleaned = re.sub(r"[\s\-\(\)\+]", "", phone)
    if cleaned.startswith("0"):
        cleaned = "91" + cleaned[1:]
    elif len(cleaned) == 10:
        cleaned = "91" + cleaned   # assume India
    return cleaned

def build_wa_url(phone: str, message: str) -> str:
    from urllib.parse import quote
    return f"https://wa.me/{format_phone(phone)}?text={quote(message)}"

def bridge_request(method: str, path: str, payload: Optional[dict] = None, timeout: int = 8) -> dict:
    headers = {}
    if WA_BRIDGE_SECRET:
        headers["X-Bridge-Secret"] = WA_BRIDGE_SECRET
    try:
        resp = requests.request(
            method,
            f"{WA_BRIDGE_URL}{path}",
            json=payload,
            headers=headers,
            timeout=timeout,
        )
        data = resp.json() if resp.content else {}
        data["reachable"] = True
        data["httpStatus"] = resp.status_code
        return data
    except Exception as e:
        return {
            "ok": False,
            "reachable": False,
            "state": "offline",
            "error": str(e),
        }

def get_auto_notify_config(conn: Optional[sqlite3.Connection] = None) -> dict:
    own = conn is None
    if own:
        conn = get_conn()
    rows = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings")}
    if own:
        conn.close()
    last_run = None
    if rows.get("auto_notify_last_run"):
        try:
            last_run = json.loads(rows["auto_notify_last_run"])
        except Exception:
            last_run = None
    return {
        "enabled": rows.get("auto_notify_enabled", "true") == "true",
        "cutoffTime": rows.get("auto_notify_time", "10:00"),
        "requireSession": rows.get("auto_notify_require_session", "true") == "true",
        "delaySec": int(rows.get("auto_notify_delay_sec", "2") or "2"),
        "collegeName": rows.get("college_name", "FaceTrack College"),
        "lastRun": last_run,
    }

def build_absence_alert_message(conn: sqlite3.Connection, student: dict, today: str, college_name: str) -> str:
    pct_row = conn.execute(
        "SELECT COUNT(DISTINCT date) as c FROM attendance WHERE studentId=? AND status='present'",
        (student["id"],)
    ).fetchone()
    total_days = conn.execute("SELECT COUNT(DISTINCT date) as c FROM attendance").fetchone()["c"]
    pct = round((pct_row["c"] / total_days) * 100) if total_days else 0
    parent_name = student.get("parentName") or "Parent/Guardian"
    extra_parts = [p for p in [student.get("cls"), student.get("branch"), student.get("year")] if p]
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
        f"Your ward *{student['name']}*{extra} was *ABSENT* today ({today}).\n\n"
        f"{note}\n\n"
        f"— FaceTrack Attendance System"
    )

def _save_auto_run_summary(summary: dict):
    conn = get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        ("auto_notify_last_run", json.dumps(summary))
    )
    conn.commit()
    conn.close()

async def run_auto_absence_notifications(manual_trigger: bool = False) -> dict:
    async with _auto_notify_lock:
        today = datetime.date.today().strftime("%Y-%m-%d")
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn = get_conn()
        cfg = get_auto_notify_config(conn)
        if not manual_trigger and not cfg["enabled"]:
            conn.close()
            return {"ok": False, "skipped": True, "reason": "Auto-alerts disabled"}

        present_ids = {
            r["studentId"]
            for r in conn.execute("SELECT studentId FROM attendance WHERE date=?", (today,))
        }
        if cfg["requireSession"] and len(present_ids) == 0:
            conn.close()
            summary = {
                "date": today, "runAt": now_str, "sent": 0, "skipped": 0, "failed": 0,
                "reason": "Waiting for at least 1 attendance record today (prevents holiday spam)",
            }
            if manual_trigger:
                _save_auto_run_summary(summary)
            return {"ok": True, **summary}

        bridge_status = await asyncio.to_thread(bridge_request, "GET", "/status")
        if not bridge_status.get("reachable") or bridge_status.get("state") != "connected":
            conn.close()
            reason = (
                "WhatsApp Bridge offline (start whatsapp-bridge)"
                if not bridge_status.get("reachable")
                else f"WhatsApp Bridge state is '{bridge_status.get('state')}' — scan QR code to connect"
            )
            summary = {"date": today, "runAt": now_str, "sent": 0, "skipped": 0, "failed": 0, "reason": reason}
            _save_auto_run_summary(summary)
            return {"ok": False, **summary}

        already_sent_ids = {
            r["student_id"]
            for r in conn.execute(
                "SELECT student_id FROM whatsapp_log WHERE sent_date=? AND status IN ('sent','bridge','api')",
                (today,)
            )
            if r["student_id"]
        }
        recent_failed_ids = set()
        if not manual_trigger:
            cutoff_fail = (datetime.datetime.utcnow() - datetime.timedelta(minutes=10)).isoformat()
            recent_failed_ids = {
                r["student_id"]
                for r in conn.execute(
                    "SELECT student_id FROM whatsapp_log WHERE sent_date=? AND status='failed' AND sent_at >= ?",
                    (today, cutoff_fail)
                )
                if r["student_id"]
            }
        all_students = [dict(r) for r in conn.execute("SELECT * FROM students ORDER BY name")]
        absent_students = [s for s in all_students if s["id"] not in present_ids]

        sent_count = 0
        skipped_count = 0
        failed_count = 0
        details = []

        for s in absent_students:
            if s["id"] in already_sent_ids or s["id"] in recent_failed_ids:
                skipped_count += 1
                continue
            phone = (s.get("parentPhone") or s.get("phone") or "").strip()
            if not phone:
                skipped_count += 1
                continue

            message = build_absence_alert_message(conn, s, today, cfg["collegeName"])
            res = await asyncio.to_thread(bridge_request, "POST", "/send", {"phone": phone, "message": message}, 15)
            ok = bool(res.get("ok"))
            status_val = "sent" if ok else "failed"
            err_msg = None if ok else (res.get("error") or "Bridge send failed")

            conn.execute("""
                INSERT INTO whatsapp_log (student_id,student_name,phone,message,status,sid,sent_at,sent_date,mode,error)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (
                s["id"], s["name"], phone, message, status_val,
                res.get("id"), datetime.datetime.utcnow().isoformat(),
                today, "auto-bridge", err_msg
            ))
            conn.commit()

            if ok:
                sent_count += 1
                already_sent_ids.add(s["id"])
            else:
                failed_count += 1
            details.append({"studentId": s["id"], "name": s["name"], "status": status_val, "error": err_msg})

            if cfg["delaySec"] > 0:
                await asyncio.sleep(cfg["delaySec"])

        conn.close()
        summary = {
            "date": today,
            "runAt": now_str,
            "sent": sent_count,
            "skipped": skipped_count,
            "failed": failed_count,
            "reason": "Completed",
        }
        _save_auto_run_summary(summary)
        return {"ok": True, **summary, "details": details}

async def _auto_notify_loop():
    await asyncio.sleep(5)
    while True:
        try:
            cfg = get_auto_notify_config()
            if cfg["enabled"]:
                now_hm = datetime.datetime.now().strftime("%H:%M")
                if now_hm >= (cfg["cutoffTime"] or "10:00"):
                    await run_auto_absence_notifications(manual_trigger=False)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[AutoNotify] Scheduler error: {e}")
        await asyncio.sleep(30)

class NotifyPayload(BaseModel):
    studentId: Optional[str] = None
    message: Optional[str] = None
    phone: Optional[str] = None
    studentName: Optional[str] = None

class AutoNotifyConfigPayload(BaseModel):
    enabled: bool = True
    cutoffTime: str = "10:00"
    requireSession: bool = True
    delaySec: int = 2

@app.get("/api/whatsapp/bridge/status", dependencies=[Depends(require_role(["admin", "teacher"]))])
def whatsapp_bridge_status():
    res = bridge_request("GET", "/status", timeout=4)
    res["bridgeUrl"] = WA_BRIDGE_URL
    return res

@app.post("/api/whatsapp/bridge/reconnect", dependencies=[Depends(require_role(["admin"]))])
def whatsapp_bridge_reconnect():
    return bridge_request("POST", "/reconnect", timeout=10)

@app.post("/api/whatsapp/bridge/logout", dependencies=[Depends(require_role(["admin"]))])
def whatsapp_bridge_logout():
    return bridge_request("POST", "/logout", timeout=10)

@app.get("/api/notify/auto-config", dependencies=[Depends(require_role(["admin", "teacher"]))])
def notify_auto_config_get():
    return get_auto_notify_config()

@app.put("/api/notify/auto-config", dependencies=[Depends(require_role(["admin"]))])
def notify_auto_config_put(payload: AutoNotifyConfigPayload):
    import re
    cutoff = (payload.cutoffTime or "10:00").strip()
    if not re.match(r"^\d{2}:\d{2}$", cutoff):
        raise HTTPException(400, "cutoffTime must be in HH:MM 24-hour format")
    conn = get_conn()
    pairs = [
        ("auto_notify_enabled", "true" if payload.enabled else "false"),
        ("auto_notify_time", cutoff),
        ("auto_notify_require_session", "true" if payload.requireSession else "false"),
        ("auto_notify_delay_sec", str(max(0, min(30, payload.delaySec)))),
    ]
    for k, v in pairs:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (k, v))
    conn.commit()
    conn.close()
    return {"ok": True, "config": get_auto_notify_config()}

@app.post("/api/notify/auto-run", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def notify_auto_run():
    return await run_auto_absence_notifications(manual_trigger=True)

@app.post("/api/notify/send", dependencies=[Depends(require_role(["admin", "teacher"]))])
def notify_send(payload: NotifyPayload):
    """Send WhatsApp automatically via Self-Hosted Bridge, Twilio if configured, or return wa.me URL."""
    conn = get_conn()
    today = datetime.date.today().strftime("%Y-%m-%d")

    student = None
    if payload.studentId:
        row = conn.execute("SELECT * FROM students WHERE id=?", (payload.studentId,)).fetchone()
        if row:
            student = dict(row)

    phone   = (student or {}).get("parentPhone") or (student or {}).get("phone") or payload.phone or ""
    name    = (student or {}).get("name") or payload.studentName or "Student"
    message = payload.message or f"Dear Parent, your ward {name} was absent today. Please ensure regular attendance."

    if not phone:
        conn.close()
        raise HTTPException(400, f"No phone number found for student {name}. Add a parent phone via Edit Student.")

    # 1. Try Self-Hosted WhatsApp Bridge first
    bridge_res = bridge_request("POST", "/send", {"phone": phone, "message": message}, timeout=15)
    if bridge_res.get("ok"):
        conn.execute("""
            INSERT INTO whatsapp_log (student_id,student_name,phone,message,status,sid,sent_at,sent_date,mode,error)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (payload.studentId, name, phone, message, "sent", bridge_res.get("id"),
              datetime.datetime.utcnow().isoformat(), today, "bridge", None))
        conn.commit()
        conn.close()
        return {"ok": True, "mode": "bridge", "id": bridge_res.get("id"), "name": name}

    # 2. Fallback to Twilio if configured
    if TWILIO_SID and TWILIO_TOKEN:
        try:
            from twilio.rest import Client
            client = Client(TWILIO_SID, TWILIO_TOKEN)
            msg = client.messages.create(body=message, from_=TWILIO_FROM, to=f"whatsapp:{phone}")
            conn.execute("""
                INSERT INTO whatsapp_log (student_id,student_name,phone,message,status,sid,sent_at,sent_date,mode,error)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (payload.studentId, name, phone, message, "sent", msg.sid,
                  datetime.datetime.utcnow().isoformat(), today, "twilio", None))
            conn.commit()
            conn.close()
            return {"ok": True, "mode": "api", "sid": msg.sid, "name": name}
        except Exception:
            pass

    # 3. Fallback to manual wa.me URL
    wa_url = build_wa_url(phone, message)
    conn.execute("""
        INSERT INTO whatsapp_log (student_id,student_name,phone,message,status,sid,sent_at,sent_date,mode,error)
        VALUES (?,?,?,?,?,?,?,?,?,?)
    """, (payload.studentId, name, phone, message, "manual", None,
          datetime.datetime.utcnow().isoformat(), today, "manual", None))
    conn.commit()
    conn.close()
    return {"ok": True, "mode": "manual", "waUrl": wa_url, "name": name}


@app.post("/api/notify/send-all", dependencies=[Depends(require_role(["admin", "teacher"]))])
def notify_send_all():
    """Send WhatsApp to all absent students today via Bridge if connected, else return wa.me links."""
    today = datetime.date.today().strftime("%Y-%m-%d")
    conn = get_conn()
    cfg = get_auto_notify_config(conn)

    all_students = [dict(r) for r in conn.execute("SELECT * FROM students ORDER BY name")]
    present_ids  = {r["studentId"] for r in conn.execute(
        "SELECT studentId FROM attendance WHERE date=?", (today,)
    )}
    absent = [s for s in all_students if s["id"] not in present_ids]

    bridge_status = bridge_request("GET", "/status", timeout=4)
    bridge_connected = bool(bridge_status.get("reachable") and bridge_status.get("state") == "connected")

    results = []
    sent_count = 0

    for s in absent:
        phone = s.get("parentPhone") or s.get("phone") or ""
        if not phone:
            continue
        message = build_absence_alert_message(conn, s, today, cfg["collegeName"])

        if bridge_connected:
            bres = bridge_request("POST", "/send", {"phone": phone, "message": message}, timeout=15)
            ok = bool(bres.get("ok"))
            conn.execute("""
                INSERT INTO whatsapp_log (student_id,student_name,phone,message,status,sid,sent_at,sent_date,mode,error)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (s["id"], s["name"], phone, message, "sent" if ok else "failed",
                  bres.get("id"), datetime.datetime.utcnow().isoformat(), today, "bridge",
                  None if ok else bres.get("error")))
            if ok:
                sent_count += 1
            results.append({"studentId": s["id"], "name": s["name"], "ok": ok, "error": bres.get("error")})
        else:
            wa_url = build_wa_url(phone, message)
            conn.execute("""
                INSERT INTO whatsapp_log (student_id,student_name,phone,message,status,sid,sent_at,sent_date,mode,error)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (s["id"], s["name"], phone, message, "manual", None,
                  datetime.datetime.utcnow().isoformat(), today, "manual", None))
            sent_count += 1
            results.append({"studentId": s["id"], "name": s["name"], "waUrl": wa_url})

    conn.commit()
    conn.close()
    return {
        "ok": True,
        "mode": "bridge" if bridge_connected else "manual",
        "sent": sent_count,
        "results": results,
    }


@app.get("/api/notify/status", dependencies=[Depends(require_role(["admin", "teacher"]))])
def notify_status():
    bridge = bridge_request("GET", "/status", timeout=3)
    bridge_connected = bool(bridge.get("reachable") and bridge.get("state") == "connected")
    twilio_configured = bool(TWILIO_SID and TWILIO_TOKEN)
    mode = "bridge" if bridge_connected else ("api" if twilio_configured else "manual")
    provider = "whatsapp-bridge" if bridge_connected else ("twilio" if twilio_configured else "whatsapp-web")
    return {
        "configured": bridge_connected or twilio_configured,
        "bridgeReachable": bool(bridge.get("reachable")),
        "bridgeConnected": bridge_connected,
        "bridgeState": bridge.get("state", "offline"),
        "bridgePhone": bridge.get("phone"),
        "bridgeName": bridge.get("name"),
        "twilioConfigured": twilio_configured,
        "mode": mode,
        "provider": provider,
    }

@app.get("/api/notify/log", dependencies=[Depends(require_role(["admin", "teacher"]))])
def notify_log():
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM whatsapp_log ORDER BY id DESC LIMIT 100"
    )]
    conn.close()
    return rows



# ─────────────────────────────────────────
# CSV EXPORT
# ─────────────────────────────────────────
@app.get("/api/export/attendance.csv", dependencies=[Depends(require_role(["admin", "teacher"]))])
def export_attendance_csv():
    conn = get_conn()
    rows = conn.execute("""
        SELECT a.studentId, a.name, a.cls, a.date, a.time, a.confidence, a.status, a.method,
               s.branch, s.year, s.roll
        FROM attendance a
        LEFT JOIN students s ON a.studentId = s.id
        ORDER BY a.date DESC, a.name
    """).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Student ID','Name','Class','Branch','Year','Roll','Date','Time','Confidence','Status','Method'])
    for r in rows:
        writer.writerow([r['studentId'], r['name'], r['cls'], r['branch'], r['year'],
                         r['roll'], r['date'], r['time'], r['confidence'], r['status'], r['method']])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=facetrack_attendance.csv"}
    )

@app.get("/api/export/students.csv", dependencies=[Depends(require_role(["admin", "teacher"]))])
def export_students_csv():
    conn = get_conn()
    rows = conn.execute("SELECT id,name,cls,section,roll,branch,year,email,phone,parentPhone,parentName,enrolled FROM students ORDER BY name").fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID','Name','Class','Section','Roll','Branch','Year','Email','Phone','Parent Phone','Parent Name','Enrolled'])
    for r in rows:
        writer.writerow([r['id'],r['name'],r['cls'],r['section'],r['roll'],r['branch'],r['year'],
                         r['email'],r['phone'],r['parentPhone'],r['parentName'],r['enrolled']])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=facetrack_students.csv"}
    )


# ─────────────────────────────────────────
# FULL DB CLEAR
# ─────────────────────────────────────────
@app.delete("/api/db", dependencies=[Depends(require_role(["admin"]))])
def clear_all():
    conn = get_conn()
    conn.executescript("""
        DELETE FROM attendance;
        DELETE FROM students;
        DELETE FROM classes;
        DELETE FROM branches;
        DELETE FROM settings;
        DELETE FROM verification_queue;
    """)
    conn.commit()
    conn.close()
    init_db()   # re-seed defaults
    return {"ok": True}
