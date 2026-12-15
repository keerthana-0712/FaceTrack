# FaceTrack — AI-Powered Smart Attendance & Student Analytics System
**ACE Engineering College**

A production-grade facial recognition attendance, timetable & late-arrival tracking, manual verification, leave/OD workflow, analytics heatmap, automated parent alerting, and PDF/Excel reporting platform.

---

## Core Architecture & Features

1. **Core Face Recognition (`@vladmandic/face-api` local models)**
   - **Multi-face detection:** Detects and marks **5–10+ students simultaneously in one frame**.
   - **Multi-angle enrollment:** Captures Front, Left, and Right angles storing multiple 128-D descriptors per student.
   - **Liveness anti-spoofing:** Eye Aspect Ratio (EAR) blink detection + landmark micro-motion tracking validated via `POST /api/recognition/liveness`.
   - **Admin-configurable thresholds:** `confidence_threshold` and `liveness_min_score` persisted in DB `settings`.

2. **Attendance, Timetable & Governance**
   - **Period-wise & subject-wise attendance** linked to `timetable_slots`.
   - **Late-arrival tracking:** Automatically marks `Late` after timetable cutoff or default cutoff time.
   - **Leave / OD workflow:** Student/Parent portal submissions; staff approval updates attendance to `Excused` / `OD`.
   - **Manual Verification & Roll-Call:** Review queue for uncertain snapshots + manual status overrides.
   - **Audit Logs:** Records every manual edit, verification approval, student update, and backup with actor & timestamp.

3. **Cameras, Offline Edge Queue & Security**
   - **Multi-camera IP/RTSP support:** OpenCV backend stream relay (`/api/cameras/{id}/stream`, `/snapshot`) alongside browser WebRTC webcams.
   - **Offline Edge Queue:** Buffers attendance in browser `IndexedDB` when offline and auto-syncs to `/api/attendance/bulk`.
   - **Security:** PBKDF2-HMAC-SHA256 passwords, JWT RBAC (`admin`, `teacher`, `student`, `parent`), restricted `ALLOWED_ORIGINS` CORS, sliding-window API rate limiting, and `.env` secrets via `python-dotenv`.

4. **Notifications, Analytics & Reports**
   - **APScheduler automation:** Daily end-of-day absent alerts, weekly/monthly PDF summaries, and daily DB backups.
   - **Automated WhatsApp notifications:** Self-Hosted WhatsApp Bridge (Node.js + Baileys) sends daily end-of-day absence alerts directly to parents with zero clicks.
   - **Analytics & Exports:** `<75%` Defaulter list, Class × Date Heatmap dashboard, formatted `.xlsx` (color-coded defaulters + summary sheet), and ReportLab PDF traditional college attendance register.

---

## Quick Start (Local Development)

1. **Configure environment:**
   ```powershell
   copy .env.example .env
   ```
2. **Backend (FastAPI + SQLite/PostgreSQL):**
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   python -m uvicorn backend.app.main:app --reload --port 8000
   ```
3. **Frontend (React + TypeScript + Tailwind):**
   ```powershell
   cd frontend
   npm install
   npm run copy-models
   npm run dev
   ```
   Open `http://localhost:5173` (production build `npm run build` is served directly by FastAPI/Nginx on port `8000` / `80`).
4. **WhatsApp Bridge (Free automated WhatsApp alerts):**
   ```powershell
   cd whatsapp-bridge
   npm install
   node bridge.js
   ```

### Default Portal Credentials
- **Admin:** `admin` / `admin123`
- **Teacher:** `teacher` / `teacher123`
- **Student Portal:** `student` / `student123`
- **Parent Portal:** `parent` / `parent123`

---

## Production Deployment (Docker + Gunicorn + Nginx + PostgreSQL)

```bash
cp .env.example .env
docker compose up --build -d
```
- **Alembic Migrations:**
  ```bash
  alembic -c backend/alembic.ini upgrade head
  ```

---

## Updated System & Software Requirements (For PPT Slide)

### Software Requirements
- **Operating System:** Windows 10/11 or Ubuntu 22.04+ LTS (Linux Docker containers in production)
- **Frontend:** React 18, TypeScript, Tailwind CSS, Vite, Recharts
- **Backend:** Python 3.13, FastAPI, Gunicorn + Uvicorn, APScheduler, Pydantic
- **Computer Vision & AI:** `@vladmandic/face-api` (128-D multi-angle descriptors + landmark liveness anti-spoofing), OpenCV (RTSP/IP camera streams)
- **Data & Reporting:** NumPy, Pandas, OpenPyXL (`.xlsx`), ReportLab (PDF Registers & Weekly/Monthly Reports)
- **Database & Migrations:** PostgreSQL 16 (`asyncpg`) + SQLAlchemy 2.0 + Alembic *(SQLite local fallback)*
- **Notifications:** Node.js + Baileys Self-Hosted WhatsApp Bridge (automated daily alerts)
- **Hosting & DevOps:** Docker, Docker Compose, Nginx Reverse Proxy, Git & GitHub

### Hardware Requirements
- **Processor:** Multi-core CPU (Intel Core i5 / Ryzen 5 or higher; optional NVIDIA GPU for server-side acceleration)
- **RAM:** Minimum 8 GB (16 GB recommended for Docker + multi-camera streams)
- **Storage:** 20 GB free SSD space (models, logs, PDF reports, DB backups)
- **Camera:** 720p/1080p USB Webcam or Classroom IP/RTSP Network Camera
