import os
import tempfile
import pytest
from fastapi.testclient import TestClient

# Use an isolated temporary database for unit/integration tests
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmp_db.name}"
os.environ["COLLEGE_NAME"] = "ACE Engineering College"
os.environ["AUTO_NOTIFY_ENABLED"] = "false"
os.environ["AUTO_BACKUP_ENABLED"] = "false"
os.environ["WA_BRIDGE_URL"] = "http://127.0.0.1:19999"

from backend.app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    try:
        os.unlink(_tmp_db.name)
    except OSError:
        pass


def _auth_header(client: TestClient, username: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_health_and_branding(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["college"] == "ACE Engineering College"


def test_rbac_and_settings(client: TestClient):
    admin_hdr = _auth_header(client, "admin", "admin123")
    teacher_hdr = _auth_header(client, "teacher", "teacher123")

    # Teacher cannot update global admin settings
    r_forbid = client.put("/api/settings", json={"confidence_threshold": "0.60"}, headers=teacher_hdr)
    assert r_forbid.status_code == 403

    r_ok = client.put("/api/settings", json={"confidence_threshold": "0.60", "liveness_min_score": "0.45"}, headers=admin_hdr)
    assert r_ok.status_code == 200
    assert r_ok.json()["settings"]["college_name"] == "ACE Engineering College"
    assert r_ok.json()["settings"]["confidence_threshold"] == "0.60"


def test_liveness_and_bulk_attendance_and_late(client: TestClient):
    teacher_hdr = _auth_header(client, "teacher", "teacher123")

    # Liveness verification endpoint
    r_live_ok = client.post("/api/recognition/liveness", json={"liveness_score": 0.82, "blink_detected": True}, headers=teacher_hdr)
    assert r_live_ok.status_code == 200 and r_live_ok.json()["passed"] is True

    r_live_fail = client.post("/api/recognition/liveness", json={"liveness_score": 0.15, "blink_detected": False}, headers=teacher_hdr)
    assert r_live_fail.status_code == 200 and r_live_fail.json()["passed"] is False

    # Bulk multi-face / offline sync attendance with late arrival time
    r_bulk = client.post(
        "/api/attendance/bulk",
        json={
            "records": [
                {"studentId": "STU001", "cls": "CS301", "subject": "Machine Learning", "date": "2026-12-15", "time": "08:55", "confidence": "0.91", "liveness_score": 0.85, "method": "live"},
                {"studentId": "STU002", "cls": "CS301", "subject": "Machine Learning", "date": "2026-12-15", "time": "09:40", "confidence": "0.88", "liveness_score": 0.80, "method": "offline-sync"},
            ]
        },
        headers=teacher_hdr,
    )
    assert r_bulk.status_code == 200
    recs = r_bulk.json()["records"]
    assert recs[0]["status"] == "present"
    assert recs[1]["status"] == "late"


def test_leave_od_workflow_and_portal_scope(client: TestClient):
    stu_hdr = _auth_header(client, "student", "student123")
    teacher_hdr = _auth_header(client, "teacher", "teacher123")

    r_sub = client.post(
        "/api/leaves",
        json={"leave_type": "od", "start_date": "2026-12-16", "end_date": "2026-12-16", "reason": "Inter-college hackathon"},
        headers=stu_hdr,
    )
    assert r_sub.status_code == 200
    leave_id = r_sub.json()["leave"]["id"]

    # Student cannot approve own leave
    assert client.post(f"/api/leaves/{leave_id}/review", json={"action": "approve"}, headers=stu_hdr).status_code == 403

    # Teacher approves -> updates attendance to OD
    r_app = client.post(f"/api/leaves/{leave_id}/review", json={"action": "approve", "review_note": "Approved OD"}, headers=teacher_hdr)
    assert r_app.status_code == 200
    assert r_app.json()["leave"]["status"] == "approved"
    assert r_app.json()["updated_days"] == 1

    # Student portal only sees own attendance
    r_att = client.get("/api/attendance", headers=stu_hdr)
    assert r_att.status_code == 200
    assert all(a["studentId"] == "STU001" for a in r_att.json())


def test_heatmap_exports_and_audit_logs(client: TestClient):
    admin_hdr = _auth_header(client, "admin", "admin123")

    r_heat = client.get("/api/analytics/heatmap?days=7", headers=admin_hdr)
    assert r_heat.status_code == 200
    assert len(r_heat.json()["dates"]) == 7

    r_xlsx = client.get("/api/export/excel", headers=admin_hdr)
    assert r_xlsx.status_code == 200
    assert "spreadsheetml" in r_xlsx.headers["content-type"]

    r_pdf = client.get("/api/export/pdf/register", headers=admin_hdr)
    assert r_pdf.status_code == 200
    assert r_pdf.content.startswith(b"%PDF")

    r_audit = client.get("/api/audit-logs", headers=admin_hdr)
    assert r_audit.status_code == 200
    assert len(r_audit.json()) > 0


def test_whatsapp_only_notifications(client: TestClient):
    teacher_hdr = _auth_header(client, "teacher", "teacher123")

    r_status = client.get("/api/notify/status", headers=teacher_hdr)
    assert r_status.status_code == 200
    st = r_status.json()
    assert st["channel"] == "whatsapp"
    assert "twilioConfigured" not in st
    assert "emailConfigured" not in st
    assert "priorityOrder" not in st

    # Manual notification without phone is rejected; no email fallback
    r_bad = client.post("/api/notify/send", json={"studentName": "NoPhone"}, headers=teacher_hdr)
    assert r_bad.status_code == 400

    # With bridge offline in test env, manual wa.me fallback works strictly over WhatsApp
    r_send = client.post("/api/notify/send", json={"studentId": "STU001"}, headers=teacher_hdr)
    assert r_send.status_code == 200
    body = r_send.json()
    assert body["ok"] is True
    assert body["channel"] == "whatsapp-web"
    assert body["waUrl"].startswith("https://wa.me/")
