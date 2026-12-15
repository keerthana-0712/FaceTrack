import datetime
import io
import os
from typing import Dict, List, Optional

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models import AttendanceRecord, Setting, Student

settings = get_settings()
REPORTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "reports")


async def _get_college_and_threshold(db: AsyncSession) -> tuple[str, int]:
    rows = {r.key: r.value for r in (await db.execute(select(Setting))).scalars().all()}
    college = rows.get("college_name") or settings.COLLEGE_NAME
    try:
        thresh = int(float(rows.get("att_threshold") or settings.DEFAULT_ATTENDANCE_THRESHOLD))
    except Exception:
        thresh = settings.DEFAULT_ATTENDANCE_THRESHOLD
    return college, thresh


async def _fetch_filtered_data(
    db: AsyncSession,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    cls: Optional[str] = None,
    branch: Optional[str] = None,
    student_id: Optional[str] = None,
):
    stu_q = select(Student).order_by(Student.cls, Student.roll, Student.name)
    if cls:
        stu_q = stu_q.where(Student.cls == cls)
    if branch:
        stu_q = stu_q.where(Student.branch == branch)
    if student_id:
        stu_q = stu_q.where(Student.id == student_id)
    students = (await db.execute(stu_q)).scalars().all()

    att_q = select(AttendanceRecord).order_by(AttendanceRecord.date.desc(), AttendanceRecord.time.desc())
    if date_from:
        att_q = att_q.where(AttendanceRecord.date >= date_from)
    if date_to:
        att_q = att_q.where(AttendanceRecord.date <= date_to)
    if cls:
        att_q = att_q.where(AttendanceRecord.cls == cls)
    if student_id:
        att_q = att_q.where(AttendanceRecord.studentId == student_id)
    records = (await db.execute(att_q)).scalars().all()

    stu_ids = {s.id for s in students}
    if branch and not student_id:
        records = [r for r in records if r.studentId in stu_ids]

    all_dates = sorted({r.date for r in records})
    return students, records, all_dates


def _compute_student_stats(students: List[Student], records: List[AttendanceRecord], all_dates: List[str], att_threshold: int):
    total_days = len(all_dates)
    present_statuses = {"present", "late", "od", "excused"}
    stats = []
    for s in students:
        stu_recs = [r for r in records if r.studentId == s.id]
        present_dates = {r.date for r in stu_recs if (r.status or "present") in present_statuses}
        late_dates = {r.date for r in stu_recs if r.status == "late"}
        od_excused = {r.date for r in stu_recs if r.status in ("od", "excused")}
        present_cnt = len(present_dates)
        absent_cnt = max(0, total_days - present_cnt)
        pct = round((present_cnt / total_days) * 100, 1) if total_days else 0.0
        is_defaulter = total_days > 0 and pct < att_threshold
        stats.append({
            "id": s.id,
            "roll": s.roll or "-",
            "name": s.name,
            "cls": s.cls or "-",
            "branch": s.branch or "-",
            "year": s.year or "-",
            "present": present_cnt,
            "late": len(late_dates),
            "od_excused": len(od_excused),
            "absent": absent_cnt,
            "total_days": total_days,
            "pct": pct,
            "is_defaulter": is_defaulter,
            "status_label": "DEFAULTER" if is_defaulter else ("GOOD" if total_days else "NO DATA"),
        })
    return stats


async def generate_excel_report(
    db: AsyncSession,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    cls: Optional[str] = None,
    branch: Optional[str] = None,
    student_id: Optional[str] = None,
) -> bytes:
    college, threshold = await _get_college_and_threshold(db)
    students, records, all_dates = await _fetch_filtered_data(db, date_from, date_to, cls, branch, student_id)
    stats = _compute_student_stats(students, records, all_dates, threshold)

    wb = openpyxl.Workbook()
    header_fill = PatternFill("solid", fgColor="0F172A")
    accent_fill = PatternFill("solid", fgColor="D1FAE5")
    warn_fill = PatternFill("solid", fgColor="FEF3C7")
    danger_fill = PatternFill("solid", fgColor="FEE2E2")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    title_font = Font(bold=True, color="0F172A", size=14)
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    # Sheet 1: Summary & Color-coded Defaulters
    ws1 = wb.active
    ws1.title = "Summary & Defaulters"
    ws1.merge_cells("A1:K1")
    ws1["A1"] = f"{college} — Attendance Summary & Defaulter Report"
    ws1["A1"].font = title_font
    ws1["A2"] = f"Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')} | Filters: Class={cls or 'All'}, Branch={branch or 'All'}, Range={date_from or 'Start'} to {date_to or 'Latest'} | Defaulter Threshold: <{threshold}%"
    ws1["A2"].font = Font(italic=True, color="475569", size=10)

    total_stu = len(stats)
    defaulters_cnt = sum(1 for x in stats if x["is_defaulter"])
    avg_pct = round(sum(x["pct"] for x in stats) / total_stu, 1) if total_stu else 0.0

    ws1["A4"] = "Total Students"
    ws1["B4"] = total_stu
    ws1["C4"] = "Avg Attendance %"
    ws1["D4"] = f"{avg_pct}%"
    ws1["E4"] = f"Defaulters (<{threshold}%)"
    ws1["F4"] = defaulters_cnt
    ws1["G4"] = "Total Class Days"
    ws1["H4"] = len(all_dates)
    for col in ("A4", "C4", "E4", "G4"):
        ws1[col].font = Font(bold=True, color="1E293B")

    headers = ["Student ID", "Roll", "Name", "Class", "Branch", "Year", "Present", "Late", "Excused/OD", "Absent", "Attendance %", "Status"]
    ws1.append([])
    ws1.append(headers)
    header_row = ws1.max_row
    for col_idx in range(1, len(headers) + 1):
        cell = ws1.cell(row=header_row, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border

    for st in stats:
        ws1.append([
            st["id"], st["roll"], st["name"], st["cls"], st["branch"], st["year"],
            st["present"], st["late"], st["od_excused"], st["absent"], st["pct"], st["status_label"],
        ])
        r_idx = ws1.max_row
        row_fill = danger_fill if st["is_defaulter"] and st["pct"] < 50 else (warn_fill if st["is_defaulter"] else accent_fill)
        for c_idx in range(1, len(headers) + 1):
            c = ws1.cell(row=r_idx, column=c_idx)
            c.border = thin_border
            if c_idx in (11, 12):
                c.fill = row_fill
                if st["is_defaulter"]:
                    c.font = Font(bold=True, color="991B1B")

    # Sheet 2: Detailed Attendance Log
    ws2 = wb.create_sheet("Attendance Records")
    det_headers = ["Date", "Time", "Student ID", "Name", "Class", "Subject", "Status", "Method", "Confidence", "Liveness", "Camera"]
    ws2.append(det_headers)
    for col_idx in range(1, len(det_headers) + 1):
        c = ws2.cell(row=1, column=col_idx)
        c.fill = header_fill
        c.font = header_font
        c.border = thin_border

    for rec in records:
        ws2.append([
            rec.date, rec.time or "-", rec.studentId, rec.name, rec.cls,
            rec.subject or "-", (rec.status or "present").upper(), rec.method or "live",
            rec.confidence or "-", f"{(rec.liveness_score or 1.0):.2f}", rec.camera_id or "webcam",
        ])

    for ws in (ws1, ws2):
        for col in ws.columns:
            max_len = 0
            col_letter = get_column_letter(col[0].column)
            for cell in col:
                val = str(cell.value or "")
                if len(val) > max_len:
                    max_len = len(val)
            ws.column_dimensions[col_letter].width = min(max(max_len + 3, 10), 40)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def generate_college_register_pdf(
    db: AsyncSession,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    cls: Optional[str] = None,
    branch: Optional[str] = None,
    student_id: Optional[str] = None,
) -> bytes:
    """Traditional college-format Attendance Register PDF using ReportLab."""
    college, threshold = await _get_college_and_threshold(db)
    students, records, all_dates = await _fetch_filtered_data(db, date_from, date_to, cls, branch, student_id)
    stats = _compute_student_stats(students, records, all_dates, threshold)

    # Show up to last 10 dates as individual P/L/A/OD columns in traditional register grid
    register_dates = all_dates[-10:]
    rec_map: Dict[tuple[str, str], str] = {}
    for r in records:
        st = (r.status or "present").lower()
        code = "P" if st == "present" else ("L" if st == "late" else ("OD" if st == "od" else ("E" if st == "excused" else "A")))
        rec_map[(r.studentId, r.date)] = code

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("RegTitle", parent=styles["Heading1"], fontSize=15, alignment=1, spaceAfter=4)
    sub_style = ParagraphStyle("RegSub", parent=styles["Normal"], fontSize=9, alignment=1, textColor=colors.HexColor("#475569"), spaceAfter=10)

    elements = [
        Paragraph(f"<b>{college}</b> — Official Attendance Register", title_style),
        Paragraph(
            f"Class: {cls or 'All'} | Branch: {branch or 'All'} | Period: {date_from or (all_dates[0] if all_dates else 'N/A')} to {date_to or (all_dates[-1] if all_dates else 'N/A')} | Generated: {datetime.datetime.now().strftime('%d-%b-%Y %H:%M')}",
            sub_style,
        ),
    ]

    date_headers = [d[5:] for d in register_dates]  # MM-DD
    table_data = [["Roll", "Student ID", "Student Name", "Class", *date_headers, "Pres.", "Total", "%", "Remark"]]

    for st in stats:
        marks = [rec_map.get((st["id"], d), "A") for d in register_dates]
        remark = "DEFAULTER" if st["is_defaulter"] else "Regular"
        table_data.append([
            st["roll"], st["id"], st["name"][:22], st["cls"],
            *marks,
            str(st["present"]), str(st["total_days"]), f"{st['pct']}%", remark,
        ])

    if len(table_data) == 1:
        table_data.append(["-", "-", "No students match filter", "-", *["-" for _ in register_dates], "0", "0", "0%", "-"])

    t = Table(table_data, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("ALIGN", (2, 1), (2, -1), "LEFT"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for r_idx, st in enumerate(stats, start=1):
        if st["is_defaulter"]:
            style_cmds.append(("TEXTCOLOR", (-1, r_idx), (-1, r_idx), colors.HexColor("#B91C1C")))
            style_cmds.append(("FONTNAME", (-1, r_idx), (-1, r_idx), "Helvetica-Bold"))
    t.setStyle(TableStyle(style_cmds))
    elements.append(t)
    elements.append(Spacer(1, 10 * mm))
    elements.append(Paragraph("Legend: P = Present, L = Late, A = Absent, OD = On-Duty, E = Excused &nbsp;&nbsp;|&nbsp;&nbsp; Faculty Signature: ________________________ &nbsp;&nbsp;&nbsp;&nbsp; HOD Signature: ________________________", styles["Normal"]))

    doc.build(elements)
    return buf.getvalue()


async def generate_summary_pdf_report(db: AsyncSession, period_label: str = "Weekly") -> bytes:
    """Weekly/Monthly Executive Attendance Summary PDF via ReportLab."""
    college, threshold = await _get_college_and_threshold(db)
    days_back = 7 if period_label.lower() == "weekly" else 30
    date_from = (datetime.date.today() - datetime.timedelta(days=days_back)).strftime("%Y-%m-%d")
    date_to = datetime.date.today().strftime("%Y-%m-%d")
    students, records, all_dates = await _fetch_filtered_data(db, date_from=date_from, date_to=date_to)
    stats = _compute_student_stats(students, records, all_dates, threshold)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f"<b>{college}</b>", styles["Title"]),
        Paragraph(f"{period_label} Attendance & Defaulter Analytics Report ({date_from} to {date_to})", styles["Heading3"]),
        Spacer(1, 4 * mm),
    ]

    total_stu = len(stats)
    defaulters = [s for s in stats if s["is_defaulter"]]
    avg_pct = round(sum(s["pct"] for s in stats) / total_stu, 1) if total_stu else 0.0

    kpi_table = Table([
        ["Enrolled Students", "Active Days", "Avg Attendance", f"Defaulters (<{threshold}%)"],
        [str(total_stu), str(len(all_dates)), f"{avg_pct}%", str(len(defaulters))],
    ], colWidths=[42 * mm, 42 * mm, 42 * mm, 45 * mm])
    kpi_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    elements.append(kpi_table)
    elements.append(Spacer(1, 6 * mm))

    elements.append(Paragraph("Student Breakdown", styles["Heading3"]))
    rows = [["ID", "Name", "Class", "Present", "Late", "Absent", "%", "Status"]]
    for s in stats:
        rows.append([s["id"], s["name"][:24], s["cls"], str(s["present"]), str(s["late"]), str(s["absent"]), f"{s['pct']}%", s["status_label"]])
    if len(rows) == 1:
        rows.append(["-", "No data", "-", "0", "0", "0", "0%", "-"])

    det_table = Table(rows, repeatRows=1)
    det_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("ALIGN", (1, 1), (1, -1), "LEFT"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
    ]))
    elements.append(det_table)
    doc.build(elements)
    return buf.getvalue()


async def save_scheduled_pdf_report(period_label: str = "Weekly") -> str:
    from ..database import AsyncSessionLocal

    os.makedirs(REPORTS_DIR, exist_ok=True)
    async with AsyncSessionLocal() as db:
        pdf_bytes = await generate_summary_pdf_report(db, period_label=period_label)
    stamp = datetime.date.today().strftime("%Y-%m-%d")
    out_path = os.path.join(REPORTS_DIR, f"facetrack_{period_label.lower()}_{stamp}.pdf")
    with open(out_path, "wb") as f:
        f.write(pdf_bytes)
    return out_path
