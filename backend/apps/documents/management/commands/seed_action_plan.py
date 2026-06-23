"""
Seed ActionPlanItem rows from the ISO QMS narrative plan tables.

The QMS markdown tables (Gap Analysis, Annual Training Plan, Internal Audit
schedule, QC/calibration schedules, KPI, Management Review, CAPA/Risk) are
captured here as structured seed data — the source tables have heterogeneous
layouts that don't parse reliably at runtime, so the curated rows live in code.

Due dates are spread across Mon/Wed/Thu within the item's quarter (instead of
piling on the quarter-end), so the calendar reads cleanly. Rows that share a
``group`` key within a standard land on the same date (e.g. a single
Management Review event). Rows with neither a ``quarter`` nor an explicit
``due_date`` stay unscheduled (shown under "Unscheduled" in the calendar).

Idempotent: a row is skipped if one with the same (standard, source_doc, title)
already exists. Re-running (e.g. from reset_to_initial) will not duplicate.

Usage:
    python manage.py seed_action_plan
    python manage.py seed_action_plan --standard ISO9001
"""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.documents.models import ActionPlanItem

User = get_user_model()

_Y = date.today().year
_QUARTER_START = {
    "Q1": date(_Y, 1, 1),
    "Q2": date(_Y, 4, 1),
    "Q3": date(_Y, 7, 1),
    "Q4": date(_Y, 10, 1),
}
_QUARTER_END = {
    "Q1": date(_Y, 3, 31),
    "Q2": date(_Y, 6, 30),
    "Q3": date(_Y, 9, 30),
    "Q4": date(_Y, 12, 31),
}
_WEEKDAYS = (0, 2, 3)  # Mon, Wed, Thu


def _weekday_dates(start, end):
    """Yield successive dates that fall on Mon/Wed/Thu within [start, end]."""
    d = start
    while d <= end:
        if d.weekday() in _WEEKDAYS:
            yield d
        d += timedelta(days=1)


def assign_due_dates(rows):
    """Resolve each row's ``due_date`` from its ``quarter`` (+ optional ``group``).

    - Rows with an explicit ``due_date`` already set are left untouched.
    - Rows with a ``quarter`` are spread across successive Mon/Wed/Thu of that
      quarter (round-robin); rows sharing a ``group`` get the same date.
    - Rows with neither stay ``due_date=None`` (unscheduled).
    The ``quarter`` / ``group`` helper keys are stripped before returning.
    """
    # date generators per quarter (lazily consumed so items spread out)
    gens = {q: _weekday_dates(_QUARTER_START[q], _QUARTER_END[q]) for q in _QUARTER_START}
    fallback = {q: _QUARTER_END[q] for q in _QUARTER_END}  # if a quarter runs out of slots
    group_dates = {}  # (quarter, group) -> date

    def next_date(q):
        try:
            return next(gens[q])
        except StopIteration:
            return fallback[q]

    out = []
    for row in rows:
        row = dict(row)
        quarter = row.pop("quarter", None)
        group = row.pop("group", None)
        if row.get("due_date") is None and quarter:
            if group is not None:
                key = (quarter, group)
                if key not in group_dates:
                    group_dates[key] = next_date(quarter)
                row["due_date"] = group_dates[key]
            else:
                row["due_date"] = next_date(quarter)
        out.append(row)
    return out


# ════════════════════════════════════════════════════════════════════════════
# ISO/IEC 17025:2017 — Laboratory
# ════════════════════════════════════════════════════════════════════════════
def _seed_rows_iso17025():
    rows = []

    src = "QMS-02 §2.2"
    for title, responsible, freq in [
        ("ประชุมคณะผู้บริหารเพื่อแสดงความมุ่งมั่น", "ผู้บริหารสูงสุด", "1 วัน"),
        ("แต่งตั้งทีมงานระบบคุณภาพ (Quality Team)", "ผู้บริหาร", "1 สัปดาห์"),
        ("ดำเนินการ Gap Analysis ตาม Requirements Matrix", "Quality Manager", "2–4 สัปดาห์"),
        ("จัดทำรายงาน Gap Analysis (ระบุ % compliance)", "Quality Manager", "1 สัปดาห์"),
        ("กำหนดขอบเขตการรับรอง (Scope of Accreditation)", "ทีมงาน", "1 สัปดาห์"),
        ("จัดทำแผนงานพัฒนาระบบ (Implementation Plan)", "Quality Manager", "1 สัปดาห์"),
    ]:
        rows.append(dict(category="gap_analysis", title=title, responsible=responsible,
                         frequency=freq, source_doc=src, quarter="Q1"))

    src = "QMS-02 §8"
    for title, freq, q in [
        ("Gap Analysis & Planning", "เดือนที่ 1–2", "Q1"),
        ("System Design + Scope Definition", "เดือนที่ 2–3", "Q1"),
        ("Document Preparation", "เดือนที่ 3–6", "Q2"),
        ("System Implementation & Training", "เดือนที่ 4–8", "Q2"),
        ("Internal Audit & Management Review", "เดือนที่ 7–9", "Q3"),
        ("Pre-Assessment (optional)", "เดือนที่ 9–10", "Q3"),
        ("Accreditation Application & Assessment", "เดือนที่ 10–13", "Q4"),
    ]:
        rows.append(dict(category="implementation", title=title, responsible="Quality Manager",
                         frequency=freq, source_doc=src, quarter=q))

    src = "QMS-06 §5.1"
    for q, title, target in [
        ("Q1", "ISO/IEC 17025:2017 — Quality Policy & Annual Objectives", "ทุกคน"),
        ("Q1", "Internal Auditor Training", "Designated Auditors"),
        ("Q1", "GDP Refresher", "ทุกคน"),
        ("Q2", "Test Method Training — TM-[XXX]", "Technical Staff"),
        ("Q2", "Measurement Uncertainty", "Technical Staff"),
        ("Q2", "Equipment Operation Refresher", "Technical Staff"),
        ("Q3", "Sampling & Sample Handling", "Technical + Sample Staff"),
        ("Q3", "Proficiency Testing Review", "Technical Manager + QM"),
        ("Q3", "Nonconforming Work & CAPA", "ทุกคน"),
        ("Q4", "Health & Safety", "ทุกคน"),
        ("Q4", "Annual Competency Evaluation", "ทุกคน"),
        ("Q4", "Management Review Preparation", "QM + TM"),
    ]:
        rows.append(dict(category="training", title=title, responsible=target,
                         frequency=q, clause_ref="6.2", source_doc=src, quarter=q))

    src = "QMS-04 §3.2"
    for title, clauses, q in [
        ("Internal Audit 1 — General, Structure & Resources (Part 1)",
         "4.1, 4.2, 5, 6.1, 6.2, 6.3", "Q1"),
        ("Internal Audit 2 — Equipment, Traceability, Providers & Methods",
         "6.4, 6.5, 6.6, 7.1, 7.2", "Q2"),
        ("Internal Audit 3 — Process Requirements (Sampling → Reporting)",
         "7.3, 7.4, 7.5, 7.6, 7.7, 7.8", "Q3"),
        ("Internal Audit 4 — Complaints, NC, Data & Management System",
         "7.9, 7.10, 7.11, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.8, 8.9", "Q4"),
    ]:
        rows.append(dict(category="internal_audit", title=title, clause_ref=clauses,
                         responsible="Lead Auditor / Quality Manager", frequency=q,
                         source_doc=src, quarter=q,
                         description="Internal audit covering ISO/IEC 17025:2017 clauses: " + clauses))

    src = "QMS-04 §2.1"
    for title, method, freq, q in [
        ("Proficiency Testing (PT)", "เข้าร่วม PT program", "≥2 ครั้ง/ปี/discipline", "Q2"),
        ("CRM Testing", "ทดสอบ Certified Reference Materials", "ทุกรอบการทดสอบ", None),
        ("Interlaboratory Comparison", "เปรียบเทียบกับห้องปฏิบัติการอื่น", "≥ปีละครั้ง", "Q3"),
        ("Replication of Tests", "ทดสอบซ้ำ retained items", "ตามความเหมาะสม", None),
        ("Blank Tests", "ทดสอบ reagent blank", "ทุกชุดการทดสอบ", None),
        ("Spike Recovery", "ทดสอบ matrix spike", "ทุกชุดการทดสอบ", None),
        ("Control Charts", "ติดตาม trend ด้วย Shewhart control chart", "ต่อเนื่อง", None),
    ]:
        rows.append(dict(category="quality_control", title=title, description=method,
                         frequency=freq, clause_ref="7.7", responsible="Technical Manager",
                         source_doc=src, quarter=q))

    src = "QMS-04 §8"
    for equip, freq in [
        ("เครื่องชั่งน้ำหนัก", "ปีละครั้ง (ภายนอก) + ทุกวันที่ใช้งาน"),
        ("เทอร์โมมิเตอร์", "ปีละครั้ง + ทุกวัน"),
        ("pH Meter", "ปีละครั้ง + ทุกครั้งก่อนใช้"),
        ("เครื่องมือวิเคราะห์สเปกตรัม", "ตามข้อกำหนดวิธีทดสอบ + ทุกชุดตัวอย่าง"),
        ("ตู้ควบคุมอุณหภูมิ", "ปีละครั้ง + ทุกวัน"),
        ("Pipette", "ปีละครั้ง + ก่อนใช้งาน"),
        ("Autoclave", "ปีละครั้ง (pressure) + ทุก cycle"),
    ]:
        rows.append(dict(category="calibration", title=f"สอบเทียบ/ตรวจสอบ: {equip}",
                         frequency=freq, clause_ref="6.4", responsible="Technical Manager",
                         source_doc=src, quarter="Q1", group="cal17025"))

    src = "QMS-08 §2.2"
    for kpi, target, freq, who in [
        ("PT Satisfactory Rate", "≥95%", "รายรอบ PT", "Technical Manager"),
        ("Test Report On-Time Delivery", "≥95%", "รายเดือน", "Quality Manager"),
        ("Customer Complaint Rate", "≤2 ครั้ง/ปี", "รายเดือน", "Quality Manager"),
        ("Equipment Calibration On-Time", "≥98%", "รายเดือน", "Technical Manager"),
        ("CAPA Closure On-Time", "≥90%", "รายเดือน", "Quality Manager"),
        ("Internal Audit Coverage", "100%", "รายปี", "Quality Manager"),
        ("Nonconforming Work Rate", "≤1%", "รายเดือน", "Quality Manager"),
        ("Training Completion Rate", "≥95%", "รายไตรมาส", "Quality Manager"),
    ]:
        rows.append(dict(category="monitoring", title=f"KPI: {kpi} (เป้า {target})",
                         frequency=freq, responsible=who, source_doc=src,
                         quarter="Q1", group="kpi17025"))

    rows.append(dict(
        category="management_review", title="Management Review (ประชุมทบทวนการบริหารประจำปี)",
        frequency="ปีละครั้ง", clause_ref="8.9", responsible="Quality Manager",
        source_doc="QMS-04 §4.2", quarter="Q4", group="mr17025",
        description=("วาระ: Internal Audit results, CAPA status, Customer feedback & complaints, "
                     "Quality Objectives achievement, PT results, Equipment & calibration status, "
                     "Resource needs, Risk & opportunities, Supplier performance, "
                     "Changes affecting QMS, Improvement initiatives"),
    ))

    src = "QMS-05 §7"
    for title, clause, freq, cat in [
        ("Complaint Management process", "7.9", "ทุกครั้งที่มี complaint", "capa"),
        ("Nonconforming Work process", "7.10", "ทุกครั้งที่พบ NC", "capa"),
        ("Corrective Action (CAPA) process", "8.7", "ตามที่จำเป็น", "capa"),
        ("Risk Management review", "8.5", "ทบทวนรายปี / เมื่อเปลี่ยนแปลง", "risk"),
        ("Continuous Improvement", "8.6", "ต่อเนื่อง", "capa"),
    ]:
        rows.append(dict(category=cat, title=title, clause_ref=clause, frequency=freq,
                         responsible="Quality Manager", source_doc=src,
                         quarter=("Q2" if "Risk" in title else None)))

    return rows


# ════════════════════════════════════════════════════════════════════════════
# Shared builder for the HLS standards (ISO 9001 / 14001 / 45001).
# All three follow Annex SL clauses 4–10; the audit split is the same shape,
# only the discipline-specific activities differ.
# ════════════════════════════════════════════════════════════════════════════
def _hls_rows(*, std_label, mgr, audits, training, qc_title, qc_rows,
             monitoring, capa_rows, gap_extra=None, qc_clause="9.1",
             cal_rows=None, cal_clause="7.1.5"):
    """Build the common HLS section set. Lists are (title, …)-tuples per section."""
    rows = []

    # Gap Analysis (QMS/EMS/OHSMS-02 §2.2)
    src = "02 §2.2"
    gap = [
        ("ประชุมผู้บริหารแสดงความมุ่งมั่น (Leadership commitment)", "ผู้บริหารสูงสุด", "1 วัน"),
        ("แต่งตั้งทีมงานระบบการจัดการ", "ผู้บริหาร", "1 สัปดาห์"),
        (f"Gap Analysis เทียบข้อกำหนด {std_label} (clause 4–10)", mgr, "2–4 สัปดาห์"),
        ("จัดทำรายงาน Gap Analysis (% compliance)", mgr, "1 สัปดาห์"),
        ("กำหนดขอบเขตระบบ (Scope) และบริบทองค์กร", "ทีมงาน", "1 สัปดาห์"),
        ("จัดทำแผนงานพัฒนาระบบ (Implementation Plan)", mgr, "1 สัปดาห์"),
    ] + list(gap_extra or [])
    for title, responsible, freq in gap:
        rows.append(dict(category="gap_analysis", title=title, responsible=responsible,
                         frequency=freq, source_doc=src, quarter="Q1"))

    # Implementation timeline (02 §8)
    src = "02 §8"
    for title, freq, q in [
        ("Gap Analysis & Planning", "เดือนที่ 1–2", "Q1"),
        ("System Design + Scope/Context Definition", "เดือนที่ 2–3", "Q1"),
        ("Document Preparation", "เดือนที่ 3–6", "Q2"),
        ("System Implementation & Training", "เดือนที่ 4–8", "Q2"),
        ("Internal Audit & Management Review", "เดือนที่ 7–9", "Q3"),
        ("Certification Application & Assessment", "เดือนที่ 10–13", "Q4"),
    ]:
        rows.append(dict(category="implementation", title=title, responsible=mgr,
                         frequency=freq, source_doc=src, quarter=q))

    # Annual Training (06 §5.1)
    src = "06 §5.1"
    for q, title, target, clause in training:
        rows.append(dict(category="training", title=title, responsible=target,
                         frequency=q, clause_ref=clause, source_doc=src, quarter=q))

    # 4 Internal Audits (04 §3.2)
    src = "04 §3.2"
    for title, clauses, q in audits:
        rows.append(dict(category="internal_audit", title=title, clause_ref=clauses,
                         responsible="Lead Auditor / " + mgr, frequency=q,
                         source_doc=src, quarter=q,
                         description=f"Internal audit covering {std_label} clauses: " + clauses))

    # Operational / QC checks (04 §2.1)
    src = "04 §2.1"
    for title, method, freq, q in qc_rows:
        rows.append(dict(category="quality_control", title=title, description=method,
                         frequency=freq, clause_ref=qc_clause, responsible=mgr,
                         source_doc=src, quarter=q))

    # Calibration / equipment monitoring (04 §8) — optional
    if cal_rows:
        src = "04 §8"
        for equip, freq in cal_rows:
            rows.append(dict(category="calibration", title=f"สอบเทียบ/ตรวจสอบ: {equip}",
                             frequency=freq, clause_ref=cal_clause, responsible=mgr,
                             source_doc=src, quarter="Q1", group="cal"))

    # KPI / Monitoring (08 §2.2)
    src = "08 §2.2"
    for kpi, target, freq, who in monitoring:
        rows.append(dict(category="monitoring", title=f"KPI: {kpi} (เป้า {target})",
                         frequency=freq, responsible=who, source_doc=src,
                         quarter="Q1", group="kpi"))

    # Management Review (04 §4.2)
    rows.append(dict(
        category="management_review", title="Management Review (ประชุมทบทวนการบริหารประจำปี)",
        frequency="ปีละครั้ง", clause_ref="9.3", responsible=mgr,
        source_doc="04 §4.2", quarter="Q4", group="mr",
        description=("วาระ: Internal audit results, CAPA status, performance vs objectives, "
                     "monitoring & measurement results, risks & opportunities, "
                     "changes affecting the system, improvement opportunities"),
    ))

    # CAPA / Improvement / Risk (05 §7)
    src = "05 §7"
    for title, clause, freq, cat, q in capa_rows:
        rows.append(dict(category=cat, title=title, clause_ref=clause, frequency=freq,
                         responsible=mgr, source_doc=src, quarter=q))

    return rows


def _seed_rows_iso9001():
    return _hls_rows(
        std_label="ISO 9001:2015", mgr="Quality Manager",
        training=[
            ("Q1", "ISO 9001:2015 — Quality Policy & Objectives", "ทุกคน", "5.2/6.2"),
            ("Q1", "Internal Auditor Training", "Designated Auditors", "9.2"),
            ("Q2", "Process Approach & Risk-based Thinking", "Process Owners", "4.4/6.1"),
            ("Q2", "Customer Requirements & Satisfaction", "Sales/QA", "8.2/9.1.2"),
            ("Q3", "Control of Nonconforming Output & CAPA", "ทุกคน", "8.7/10.2"),
            ("Q4", "Management Review Preparation", "QM + Top Mgmt", "9.3"),
        ],
        audits=[
            ("Internal Audit 1 — Context, Leadership & Planning", "4, 5, 6", "Q1"),
            ("Internal Audit 2 — Support (Resources, Competence, Docs)", "7.1, 7.2, 7.3, 7.4, 7.5", "Q2"),
            ("Internal Audit 3 — Operation", "8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7", "Q3"),
            ("Internal Audit 4 — Performance Evaluation & Improvement", "9.1, 9.2, 9.3, 10.1, 10.2, 10.3", "Q4"),
        ],
        qc_title="Process control", qc_clause="8.5",
        qc_rows=[
            ("Incoming Inspection", "ตรวจรับวัตถุดิบตามเกณฑ์", "ทุก lot", None),
            ("In-process Inspection", "ตรวจระหว่างผลิตตาม control plan", "ต่อเนื่อง", None),
            ("Final Inspection", "ตรวจผลิตภัณฑ์สำเร็จก่อนส่งมอบ", "ทุก lot", None),
            ("Customer Satisfaction Survey", "สำรวจความพึงพอใจลูกค้า", "รายไตรมาส", "Q3"),
        ],
        cal_rows=[
            ("เครื่องมือวัด/เกจ (Measuring & Monitoring Equipment)", "ปีละครั้ง + ก่อนใช้งาน"),
            ("เครื่องชั่ง", "ปีละครั้ง + daily check"),
        ],
        cal_clause="7.1.5",
        monitoring=[
            ("On-time Delivery", "≥95%", "รายเดือน", "Quality Manager"),
            ("Customer Complaints", "≤2 ครั้ง/ปี", "รายเดือน", "Quality Manager"),
            ("Nonconformity Rate", "≤1%", "รายเดือน", "Quality Manager"),
            ("CAPA Closure On-Time", "≥90%", "รายเดือน", "Quality Manager"),
            ("Internal Audit Coverage", "100%", "รายปี", "Quality Manager"),
            ("Training Completion Rate", "≥95%", "รายไตรมาส", "Quality Manager"),
        ],
        capa_rows=[
            ("Customer Complaint handling", "8.7", "ทุกครั้งที่มี complaint", "capa", None),
            ("Nonconforming Output control", "8.7", "ทุกครั้งที่พบ NC", "capa", None),
            ("Corrective Action (CAPA)", "10.2", "ตามที่จำเป็น", "capa", None),
            ("Risk & Opportunity review", "6.1", "ทบทวนรายปี / เมื่อเปลี่ยนแปลง", "risk", "Q2"),
            ("Continual Improvement", "10.3", "ต่อเนื่อง", "capa", None),
        ],
    )


def _seed_rows_iso14001():
    return _hls_rows(
        std_label="ISO 14001:2015", mgr="EMS Manager",
        gap_extra=[("จัดทำทะเบียนประเด็นปัญหาสิ่งแวดล้อม (Environmental Aspects)", "EMS Manager", "2 สัปดาห์")],
        training=[
            ("Q1", "ISO 14001:2015 — Environmental Policy & Objectives", "ทุกคน", "5.2/6.2"),
            ("Q1", "Internal Auditor Training", "Designated Auditors", "9.2"),
            ("Q2", "Environmental Aspects & Impacts Identification", "ทุกแผนก", "6.1.2"),
            ("Q2", "Compliance Obligations (legal & other)", "EMS team", "6.1.3"),
            ("Q3", "Emergency Preparedness & Response Drill", "ทุกคน", "8.2"),
            ("Q4", "Management Review Preparation", "EMS Mgr + Top Mgmt", "9.3"),
        ],
        audits=[
            ("Internal Audit 1 — Context, Leadership & Planning", "4, 5, 6.1, 6.2", "Q1"),
            ("Internal Audit 2 — Aspects, Compliance Obligations & Support", "6.1.2, 6.1.3, 7.1, 7.2, 7.3, 7.4, 7.5", "Q2"),
            ("Internal Audit 3 — Operational Control & Emergency", "8.1, 8.2", "Q3"),
            ("Internal Audit 4 — Performance Evaluation & Improvement", "9.1, 9.1.2, 9.2, 9.3, 10.1, 10.2, 10.3", "Q4"),
        ],
        qc_title="Operational control", qc_clause="8.1",
        qc_rows=[
            ("Waste Management monitoring", "ตรวจการคัดแยก/กำจัดของเสียตามกฎหมาย", "รายเดือน", None),
            ("Wastewater / Air emission monitoring", "ตรวจวัดค่ามลพิษตามที่กฎหมายกำหนด", "รายไตรมาส", "Q2"),
            ("Resource consumption (energy/water)", "บันทึกและติดตามการใช้ทรัพยากร", "รายเดือน", None),
            ("Emergency drill", "ซ้อมแผนฉุกเฉินด้านสิ่งแวดล้อม", "ปีละครั้ง", "Q3"),
        ],
        cal_rows=[
            ("เครื่องมือตรวจวัดสิ่งแวดล้อม (monitoring equipment)", "ปีละครั้ง + ก่อนใช้งาน"),
        ],
        cal_clause="9.1.1",
        monitoring=[
            ("Compliance Obligations met", "100%", "รายไตรมาส", "EMS Manager"),
            ("Environmental Incidents", "0", "รายเดือน", "EMS Manager"),
            ("Waste Recycling Rate", "≥ target", "รายเดือน", "EMS Manager"),
            ("Energy Consumption vs target", "≤ target", "รายเดือน", "EMS Manager"),
            ("CAPA Closure On-Time", "≥90%", "รายเดือน", "EMS Manager"),
            ("Internal Audit Coverage", "100%", "รายปี", "EMS Manager"),
        ],
        capa_rows=[
            ("Environmental Nonconformity & CAPA", "10.2", "ทุกครั้งที่พบ NC", "capa", None),
            ("Compliance Evaluation", "9.1.2", "รายไตรมาส", "monitoring", "Q2"),
            ("Environmental Risk & Opportunity review", "6.1", "ทบทวนรายปี / เมื่อเปลี่ยนแปลง", "risk", "Q2"),
            ("Continual Improvement", "10.3", "ต่อเนื่อง", "capa", None),
        ],
    )


def _seed_rows_iso45001():
    return _hls_rows(
        std_label="ISO 45001:2018", mgr="OH&S Manager",
        gap_extra=[("จัดทำ HIRA (Hazard Identification & Risk Assessment)", "OH&S Manager", "2–3 สัปดาห์")],
        training=[
            ("Q1", "ISO 45001:2018 — OH&S Policy & Objectives", "ทุกคน", "5.2/6.2"),
            ("Q1", "Internal Auditor Training", "Designated Auditors", "9.2"),
            ("Q1", "Worker Consultation & Participation", "ทุกคน", "5.4"),
            ("Q2", "Hazard Identification & Risk Assessment (HIRA)", "ทุกแผนก", "6.1.2"),
            ("Q3", "Emergency Preparedness & Response Drill", "ทุกคน", "8.2"),
            ("Q3", "Incident Investigation", "Supervisors + OH&S", "10.2"),
            ("Q4", "Management Review Preparation", "OH&S Mgr + Top Mgmt", "9.3"),
        ],
        audits=[
            ("Internal Audit 1 — Context, Leadership, Consultation & Planning", "4, 5, 5.4, 6.1, 6.2", "Q1"),
            ("Internal Audit 2 — Hazard/Risk, Legal & Support", "6.1.2, 6.1.3, 7.1, 7.2, 7.3, 7.4, 7.5", "Q2"),
            ("Internal Audit 3 — Operational Control & Emergency", "8.1, 8.1.2, 8.2", "Q3"),
            ("Internal Audit 4 — Performance Evaluation & Improvement", "9.1, 9.1.2, 9.2, 9.3, 10.1, 10.2, 10.3", "Q4"),
        ],
        qc_title="Operational control", qc_clause="8.1",
        qc_rows=[
            ("Workplace Safety Inspection", "ตรวจความปลอดภัยพื้นที่ทำงาน", "รายเดือน", None),
            ("PPE Compliance check", "ตรวจการใช้อุปกรณ์ป้องกันส่วนบุคคล", "รายสัปดาห์", None),
            ("Permit-to-Work audit", "ตรวจระบบใบอนุญาตทำงานเสี่ยง", "รายเดือน", None),
            ("Emergency drill (fire/chemical)", "ซ้อมแผนเหตุฉุกเฉิน", "≥ปีละครั้ง", "Q3"),
            ("Occupational Health monitoring", "ตรวจสุขภาพตามปัจจัยเสี่ยง", "ปีละครั้ง", "Q2"),
        ],
        cal_rows=[
            ("เครื่องมือตรวจวัดสภาพแวดล้อมการทำงาน (noise/light/heat)", "ปีละครั้ง + ก่อนใช้งาน"),
        ],
        cal_clause="9.1.1",
        monitoring=[
            ("Lost-Time Injury Frequency Rate (LTIFR)", "0", "รายเดือน", "OH&S Manager"),
            ("Near-miss reports", "≥ target", "รายเดือน", "OH&S Manager"),
            ("Legal Compliance met", "100%", "รายไตรมาส", "OH&S Manager"),
            ("Safety Training Completion", "≥95%", "รายไตรมาส", "OH&S Manager"),
            ("CAPA Closure On-Time", "≥90%", "รายเดือน", "OH&S Manager"),
            ("Internal Audit Coverage", "100%", "รายปี", "OH&S Manager"),
        ],
        capa_rows=[
            ("Incident Investigation & CAPA", "10.2", "ทุกครั้งที่เกิดเหตุ", "capa", None),
            ("Nonconformity control", "10.2", "ทุกครั้งที่พบ NC", "capa", None),
            ("Compliance Evaluation", "9.1.2", "รายไตรมาส", "monitoring", "Q2"),
            ("OH&S Risk & Opportunity review", "6.1", "ทบทวนรายปี / เมื่อเปลี่ยนแปลง", "risk", "Q2"),
            ("Continual Improvement", "10.3", "ต่อเนื่อง", "capa", None),
        ],
    )


SEEDERS = {
    "ISO9001": _seed_rows_iso9001,
    "ISO14001": _seed_rows_iso14001,
    "ISO17025": _seed_rows_iso17025,
    "ISO45001": _seed_rows_iso45001,
}


class Command(BaseCommand):
    help = "Seed ActionPlanItem rows from the ISO QMS plan tables (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--standard", default=None,
                            help="Limit to one standard (e.g. ISO9001)")

    def handle(self, *args, **options):
        only = options["standard"]

        owner = User.objects.filter(username="doc.controller").first() or \
            User.objects.filter(is_superuser=True).first()
        if owner is None:
            self.stderr.write(self.style.ERROR("No owner user found. Run seed_data first."))
            return

        created, skipped = 0, 0
        for standard, fn in SEEDERS.items():
            if only and standard != only:
                continue
            for row in assign_due_dates(fn()):
                exists = ActionPlanItem.objects.filter(
                    standard=standard, source_doc=row.get("source_doc", ""),
                    title=row["title"],
                ).exists()
                if exists:
                    skipped += 1
                    continue
                ActionPlanItem.objects.create(standard=standard, created_by=owner, **row)
                created += 1

        self.stdout.write(self.style.SUCCESS(f"Action plan: created {created}, skipped {skipped}."))

        # Ensure the managed responsible-party enum reflects the seeded values.
        from apps.documents.services import seed_responsible_parties
        rp = seed_responsible_parties()
        self.stdout.write(self.style.SUCCESS(f"Responsible parties: +{rp}."))
