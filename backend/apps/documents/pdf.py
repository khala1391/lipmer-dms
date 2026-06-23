"""Reusable reportlab helpers: configurable letterhead, data tables, filter
caption, and a user+timestamp footer. Used by the audit-log and action-plan
PDF exports. Letterhead values come from the admin-configurable ReportSetting."""
import os
from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

COMPANY_NAME = "Lipmer DMS"
COMPANY_SUB = "ISO Document Management System"
COMPANY_ADDR = ""
COMPANY_CONTACT = ""

# Register a Thai-capable font (TLWG Garuda, installed via fonts-thai-tlwg-ttf)
# so Thai content renders instead of black boxes. Falls back to Helvetica.
FONT = "Helvetica"
FONT_BOLD = "Helvetica-Bold"
_TLWG = "/usr/share/fonts/truetype/tlwg"
try:
    if os.path.exists(f"{_TLWG}/Garuda.ttf"):
        pdfmetrics.registerFont(TTFont("Garuda", f"{_TLWG}/Garuda.ttf"))
        pdfmetrics.registerFont(TTFont("Garuda-Bold", f"{_TLWG}/Garuda-Bold.ttf"))
        pdfmetrics.registerFontFamily(
            "Garuda", normal="Garuda", bold="Garuda-Bold",
            italic="Garuda", boldItalic="Garuda-Bold",
        )
        FONT, FONT_BOLD = "Garuda", "Garuda-Bold"
except Exception:
    pass


def _name(user):
    if not user:
        return "—"
    return (f"{user.first_name} {user.last_name}".strip() or user.username)


def styles():
    s = getSampleStyleSheet()
    # Apply the Thai-capable font to the built-in styles we reuse.
    for name in ("Normal", "Title", "Heading1", "Heading3"):
        s[name].fontName = FONT
    s.add(ParagraphStyle("Company", parent=s["Title"], fontName=FONT_BOLD, fontSize=15, alignment=TA_CENTER, spaceAfter=2))
    s.add(ParagraphStyle("CompanySub", parent=s["Normal"], fontName=FONT, fontSize=10, alignment=TA_CENTER, spaceAfter=1))
    s.add(ParagraphStyle("CompanyMeta", parent=s["Normal"], fontName=FONT, fontSize=8, alignment=TA_CENTER, textColor=colors.grey))
    s.add(ParagraphStyle("ReportTitle", parent=s["Heading1"], fontName=FONT_BOLD, fontSize=14, spaceBefore=10, spaceAfter=6))
    s.add(ParagraphStyle("Section", parent=s["Heading3"], fontName=FONT_BOLD, fontSize=11, spaceBefore=10, spaceAfter=4))
    return s


def _esc(text):
    """Escape ampersands so reportlab's mini-markup doesn't choke on '&'."""
    return (text or "").replace("&", "&amp;")


def letterhead(elements, st):
    # Read the admin-configurable letterhead, falling back to the constants.
    name, sub, addr, contact = COMPANY_NAME, COMPANY_SUB, COMPANY_ADDR, COMPANY_CONTACT
    try:
        from apps.documents.models import ReportSetting
        rs = ReportSetting.get_solo()
        name, sub, addr, contact = (
            _esc(rs.header), _esc(rs.sub_header), _esc(rs.address), _esc(rs.contact),
        )
    except Exception:
        pass
    elements.append(Paragraph(name, st["Company"]))
    if sub:
        elements.append(Paragraph(sub, st["CompanySub"]))
    if addr:
        elements.append(Paragraph(addr, st["CompanyMeta"]))
    if contact:
        elements.append(Paragraph(contact, st["CompanyMeta"]))
    elements.append(Spacer(1, 4))
    line = Table([[""]], colWidths=[170 * mm], rowHeights=[1])
    line.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, -1), 1.2, colors.HexColor("#1f3a93"))]))
    elements.append(line)
    elements.append(Spacer(1, 8))


def filter_caption(elements, st, filters):
    """Stamp the applied filter criteria under the report title.

    `filters` is a list of (label, value) pairs; empty values become "All".
    """
    parts = [f"<b>{label}:</b> {_esc(value) or 'All'}" for label, value in filters]
    text = "Filters — " + "&nbsp;&nbsp;|&nbsp;&nbsp;".join(parts) if parts else "Filters — All"
    elements.append(Paragraph(text, st["CompanyMeta"]))
    elements.append(Spacer(1, 4))


def data_table(header, rows, st, col_widths=None, nowrap_cols=()):
    """Render a table. `nowrap_cols` is a set of column indexes whose cells are
    kept on a single line (plain strings, no Paragraph wrapping) — use for short
    fixed tokens like codes/dates so they don't wrap awkwardly."""
    head_style = ParagraphStyle(
        "TableHead", parent=st["Normal"], fontName=FONT_BOLD, fontSize=9, textColor=colors.white,
    )
    head = [Paragraph(_esc(h), head_style) for h in header]
    body = []
    for r in rows:
        cells = []
        for j, c in enumerate(r):
            text = _esc(str(c)) if c not in (None, "") else "—"
            if j in nowrap_cols:
                cells.append(text)  # plain string → single line, no wrap
            else:
                cells.append(Paragraph(text, st["Normal"]))
        body.append(cells)
    t = Table([head] + body, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a93")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f7fa")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def _footer(user_label):
    stamp = f"Generated by {user_label} at {timezone.localtime().strftime('%Y-%m-%d %H:%M')}"

    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.grey)
        canvas.drawString(20 * mm, 12 * mm, stamp)
        canvas.drawRightString(195 * mm, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()
    return draw


def render_pdf(filename, build_fn, user):
    """build_fn(elements, styles) appends flowables; returns an attachment response."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        topMargin=18 * mm, bottomMargin=20 * mm, leftMargin=20 * mm, rightMargin=15 * mm,
    )
    st = styles()
    elements = []
    build_fn(elements, st)
    footer = _footer(_name(user))
    doc.build(elements, onFirstPage=footer, onLaterPages=footer)
    pdf = buffer.getvalue()
    buffer.close()
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp
