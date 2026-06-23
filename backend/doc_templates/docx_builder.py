"""Controlled-document DOCX/PDF builder (revise format here).

A custom markdown renderer turns each document's `content_text` into a properly formatted
ISO controlled document; ``build_docx(doc, filled, stamp)`` builds the .docx and ``to_pdf``
converts it via LibreOffice headless. Key features:
  * cover block stripped from the body (feeds the running header / cover only);
  * real Word **multilevel-list** numbering (7.4 → 7.4.1, auto) and dash bullets;
  * a real **Table of Contents** field (page 2) updated on open;
  * special sections auto-generated: Associated Records (from references, else blank rows)
    and Revision History (from versions, from rev 0);
  * template mode seeds each generic section (from §3) with 3 deletable starters;
  * a single Thai font (``BODY_FONT``) sized for Angsana New.
``embed_thumbnail`` injects a first-page preview so Explorer shows the content as an icon.
"""
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile

from docx import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Inches, Pt

LOGO_PATH = os.path.join(os.path.dirname(__file__), "logo.jpeg")

# Single source for the document font. Angsana New is Word-native; the server LibreOffice
# substitutes the metric-compatible Laksaman (see doc_templates/fonts.conf).
BODY_FONT = "Angsana New"
BODY_SIZE = 16  # Angsana has a small body — 16pt ≈ Sarabun 14pt

SECTIONS = {
    "QM": ["1. Quality Policy", "2. Quality Objectives", "3. Scope", "4. Organization",
           "5. References", "6. Document Control", "7. Responsibilities",
           "8. Associated Records", "9. Revision History"],
    "SOP": ["1. Purpose", "2. Scope", "3. Definitions & Abbreviations", "4. Responsibilities",
            "5. Procedure", "6. Health & Safety", "7. References", "8. Acceptance Criteria",
            "9. Associated Records", "10. Revision History"],
    "WI": ["1. Purpose", "2. Scope", "3. Equipment & Materials", "4. Pre-checks",
           "5. Step-by-step Instructions", "6. Precautions", "7. References",
           "8. Associated Records", "9. Revision History"],
    "TM": ["1. Principle", "2. Scope", "3. Apparatus & Reagents", "4. Sample Preparation",
           "5. Procedure", "6. Calculation", "7. Quality Control", "8. Acceptance Criteria",
           "9. Associated Records", "10. Revision History"],
    "TMV": ["1. Objective", "2. Scope", "3. Method Summary", "4. Validation Parameters",
            "5. Results", "6. Measurement Uncertainty", "7. Conclusion", "8. References",
            "9. Associated Records", "10. Revision History"],
    "FM": ["1. Form Header", "2. Fields", "3. Instructions for Use",
           "9. Associated Records", "10. Revision History"],
}
DEFAULT_SECTIONS = SECTIONS["SOP"]

WATERMARK = {
    "draft": "DRAFT", "rejected": "DRAFT", "in_review": "DRAFT", "pending_approval": "DRAFT",
    "published": "CONTROLLED COPY", "obsolete": "OBSOLETE", "archived": "ARCHIVED",
}


# ── font / paragraph helpers ─────────────────────────────────────────────
MONO_FONT = "Consolas"


def _set_run_font(run, size=BODY_SIZE, bold=None, italic=None, strike=None, mono=False):
    font_name = MONO_FONT if mono else BODY_FONT
    run.font.name = font_name
    run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    if strike is not None:
        run.font.strike = strike
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs"):
        rfonts.set(qn(attr), font_name)
    szcs = OxmlElement("w:szCs")
    szcs.set(qn("w:val"), str(int(size * 2)))
    rpr.append(szcs)


# ── lightweight LaTeX → readable-unicode (no dependency) ─────────────────
_LATEX_SYMBOLS = {
    r"\times": "×", r"\cdot": "·", r"\div": "÷", r"\pm": "±", r"\mp": "∓",
    r"\leq": "≤", r"\le": "≤", r"\geq": "≥", r"\ge": "≥", r"\neq": "≠", r"\ne": "≠",
    r"\approx": "≈", r"\equiv": "≡", r"\sim": "∼", r"\propto": "∝",
    r"\rightarrow": "→", r"\to": "→", r"\leftarrow": "←", r"\Rightarrow": "⇒",
    r"\infty": "∞", r"\partial": "∂", r"\nabla": "∇", r"\sum": "∑", r"\prod": "∏",
    r"\int": "∫", r"\sqrt": "√", r"\degree": "°", r"\circ": "°", r"\percent": "%",
    r"\alpha": "α", r"\beta": "β", r"\gamma": "γ", r"\delta": "δ", r"\Delta": "Δ",
    r"\theta": "θ", r"\lambda": "λ", r"\mu": "µ", r"\sigma": "σ", r"\Sigma": "Σ",
    r"\pi": "π", r"\rho": "ρ", r"\phi": "φ", r"\omega": "ω", r"\Omega": "Ω",
    r"\%": "%", r"\&": "&", r"\#": "#", r"\$": "$", r"\{": "{", r"\}": "}",
    r"\,": " ", r"\;": " ", r"\:": " ", r"\!": "", r"\quad": "  ", r"\qquad": "    ",
}
_SUBSCRIPT = {
    "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄", "5": "₅", "6": "₆", "7": "₇",
    "8": "₈", "9": "₉", "+": "₊", "-": "₋", "=": "₌", "(": "₍", ")": "₎",
    "a": "ₐ", "e": "ₑ", "o": "ₒ", "x": "ₓ", "i": "ᵢ", "j": "ⱼ", "n": "ₙ",
    "m": "ₘ", "p": "ₚ", "s": "ₛ", "t": "ₜ", "r": "ᵣ", "u": "ᵤ", "v": "ᵥ",
}
_SUPERSCRIPT = {
    "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷",
    "8": "⁸", "9": "⁹", "+": "⁺", "-": "⁻", "=": "⁼", "(": "⁽", ")": "⁾", "n": "ⁿ",
    "i": "ⁱ",
}
# numerator/denominator may contain ONE nested {...} (e.g. \frac{F_{est}}{1000})
_BRACE = r"\{(?:[^{}]|\{[^{}]*\})*\}"
_RE_FRAC = re.compile(rf"\\frac\s*({_BRACE})\s*({_BRACE})")
_RE_ACCENT = re.compile(r"\\(bar|hat|vec|tilde|dot)\s*\{([^{}]*)\}")
_ACCENT_COMB = {"bar": "̄", "hat": "̂", "vec": "⃗", "tilde": "̃", "dot": "̇"}
_RE_TEXT = re.compile(r"\\(?:text|mathrm|mathbf|mathit|operatorname)\s*\{([^{}]*)\}")
_RE_SUB = re.compile(r"_\{([^{}]*)\}|_(\S)")
_RE_SUP = re.compile(r"\^\{([^{}]*)\}|\^(\S)")


def _to_sub(s):
    return "".join(_SUBSCRIPT.get(c, c) for c in s) if all(c in _SUBSCRIPT for c in s) else "_" + s


def _to_sup(s):
    return "".join(_SUPERSCRIPT.get(c, c) for c in s) if all(c in _SUPERSCRIPT for c in s) else "^" + s


def _normalize_latex(expr):
    """Resolve the non-sub/sup LaTeX (symbols, \\frac, \\text, accents) to plain text,
    but KEEP `_{..}` / `^{..}` / `_x` / `^x` markers for the segment splitter."""
    s = expr.strip()
    # unwrap \text{...}/\mathrm{...} etc. (repeat for adjacent groups)
    for _ in range(4):
        new = _RE_TEXT.sub(r"\1", s)
        if new == s:
            break
        s = new
    # accents: \bar{X} -> X + combining mark
    s = _RE_ACCENT.sub(lambda m: m.group(2) + _ACCENT_COMB[m.group(1)], s)
    # \frac{a}{b} -> (a)/(b) — parenthesize so sub/sup inside survive cleanly
    for _ in range(4):
        new = _RE_FRAC.sub(r"\1/\2", s)
        if new == s:
            break
        s = new
    # symbol commands (longest first so \leq matches before \le)
    for cmd in sorted(_LATEX_SYMBOLS, key=len, reverse=True):
        s = s.replace(cmd, _LATEX_SYMBOLS[cmd])
    # drop unknown \commands (keep the word), but DO NOT touch _ ^ { }
    s = re.sub(r"\\([A-Za-z]+)", r"\1", s)
    s = s.replace("\\", "")
    return s


# token: _{...} | ^{...} | _x | ^x  → captured for real sub/sup runs
_RE_SCRIPT = re.compile(r"(_)\{([^{}]*)\}|(\^)\{([^{}]*)\}|(_)(\S)|(\^)(\S)")


def latex_to_segments(expr):
    """Return [(text, vert)] segments where vert ∈ {None,'sub','sup'} so the caller
    can emit REAL Word subscript/superscript runs (works for any character)."""
    s = _normalize_latex(expr)
    segs = []
    pos = 0
    for m in _RE_SCRIPT.finditer(s):
        if m.start() > pos:
            segs.append((s[pos:m.start()], None))
        if m.group(1):       # _{...}
            segs.append((m.group(2), "sub"))
        elif m.group(3):     # ^{...}
            segs.append((m.group(4), "sup"))
        elif m.group(5):     # _x
            segs.append((m.group(6), "sub"))
        elif m.group(7):     # ^x
            segs.append((m.group(8), "sup"))
        pos = m.end()
    if pos < len(s):
        segs.append((s[pos:], None))
    # tidy leftover braces and doubled spaces in the base (non-script) segments
    out = []
    for text, vert in segs:
        if vert is None:
            text = text.replace("{", "").replace("}", "")
            text = re.sub(r"\s{2,}", " ", text)
        out.append((text, vert))
    return [(t, v) for t, v in out if t != ""]


def latex_to_unicode(expr):
    """Flat-string rendering (unicode sub/sup where possible) — used where real
    runs aren't available (headings, plain-text fallbacks)."""
    parts = []
    for text, vert in latex_to_segments(expr):
        if vert == "sub":
            parts.append(_to_sub(text))
        elif vert == "sup":
            parts.append(_to_sup(text))
        else:
            parts.append(text)
    return re.sub(r"\s{2,}", " ", "".join(parts)).strip()


# ── inline markdown → styled runs ────────────────────────────────────────
# NOTE on __bold__: only treat a __…__ pair as bold when it is NOT part of a longer
# run of underscores (fill-in-the-blank lines like "____" or "Lot#: ______" must stay
# literal). We require a non-underscore right after the opening __ and right before the
# closing __, and forbid a 3rd underscore touching either delimiter.
_RE_INLINE = re.compile(
    r"(?P<code>`[^`]+`)"
    r"|(?P<bold>\*\*[^*]+\*\*|(?<!_)__(?!_)[^_]+(?<!_)__(?!_))"
    r"|(?P<italic>\*[^*\s][^*]*\*)"
    r"|(?P<strike>~~[^~]+~~)"
    r"|(?P<math>\$[^$]+\$)"
    r"|(?P<link>\[[^\]]+\]\([^)]+\))"
)
_RE_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
# only flag __ as a marker when it's a real bold delimiter (not a blank-fill run)
_INLINE_MARKERS = re.compile(r"\*\*|(?<!_)__(?!_)[^_]+(?<!_)__(?!_)|~~|\*|`|\$")


def _strip_inline_markers(text):
    """Remove inline markdown markers (for headings/titles where styling is dropped)."""
    text = _RE_LINK.sub(r"\1", text)
    text = re.sub(r"\$([^$]+)\$", lambda m: latex_to_unicode(m.group(1)), text)
    return _INLINE_MARKERS.sub("", text)


def _set_vert_align(run, val):
    """val = 'subscript' | 'superscript' — real Word vertical alignment."""
    rpr = run._element.get_or_add_rPr()
    va = OxmlElement("w:vertAlign")
    va.set(qn("w:val"), val)
    rpr.append(va)


def _add_math(paragraph, expr, size=None, bold=None):
    """Emit a LaTeX fragment as real runs with true sub/superscript formatting."""
    size = size or BODY_SIZE
    for text, vert in latex_to_segments(expr):
        run = paragraph.add_run(text)
        _set_run_font(run, size=size, bold=bold)
        if vert == "sub":
            _set_vert_align(run, "subscript")
        elif vert == "sup":
            _set_vert_align(run, "superscript")


def _add_inline(paragraph, text, size=None, bold=None):
    """Append runs to `paragraph`, parsing inline markdown (bold/italic/code/math/strike/link)."""
    size = size or BODY_SIZE
    pos = 0
    for m in _RE_INLINE.finditer(text):
        if m.start() > pos:
            _set_run_font(paragraph.add_run(text[pos:m.start()]), size=size, bold=bold)
        kind = m.lastgroup
        tok = m.group()
        if kind == "code":
            _set_run_font(paragraph.add_run(tok[1:-1]), size=size, bold=bold, mono=True)
        elif kind == "bold":
            _set_run_font(paragraph.add_run(tok[2:-2]), size=size, bold=True)
        elif kind == "italic":
            _set_run_font(paragraph.add_run(tok[1:-1]), size=size, bold=bold, italic=True)
        elif kind == "strike":
            _set_run_font(paragraph.add_run(tok[2:-2]), size=size, bold=bold, strike=True)
        elif kind == "math":
            _add_math(paragraph, tok[1:-1], size=size, bold=bold)
        elif kind == "link":
            lm = _RE_LINK.match(tok)
            _set_run_font(paragraph.add_run(lm.group(1)), size=size, bold=bold)
        pos = m.end()
    if pos < len(text):
        _set_run_font(paragraph.add_run(text[pos:]), size=size, bold=bold)


def _para(docx, text="", style=None, size=BODY_SIZE, bold=None, align=None):
    p = docx.add_paragraph(style=style)
    if align is not None:
        p.alignment = align
    if text:
        if _INLINE_MARKERS.search(text):
            _add_inline(p, text, size=size, bold=bold)
        else:
            _set_run_font(p.add_run(text), size=size, bold=bold)
    return p


def _field(paragraph, instr, size=10):
    run = paragraph.add_run()
    _set_run_font(run, size=size)
    begin = OxmlElement("w:fldChar"); begin.set(qn("w:fldCharType"), "begin")
    instr_el = OxmlElement("w:instrText"); instr_el.set(qn("xml:space"), "preserve")
    instr_el.text = instr
    end = OxmlElement("w:fldChar"); end.set(qn("w:fldCharType"), "end")
    run._r.append(begin); run._r.append(instr_el); run._r.append(end)


# ── Word numbering (real multilevel list) ────────────────────────────────
def _numbering(docx):
    return docx.part.numbering_part.element


def _next_ids(numbering):
    abs_ids = [int(a.get(qn("w:abstractNumId"))) for a in numbering.findall(qn("w:abstractNum"))]
    num_ids = [int(n.get(qn("w:numId"))) for n in numbering.findall(qn("w:num"))]
    return (max(abs_ids) + 1 if abs_ids else 0), (max(num_ids) + 1 if num_ids else 1)


def _add_list_def(docx, lvl_xml):
    numbering = _numbering(docx)
    aid, nid = _next_ids(numbering)
    abstract = parse_xml(
        f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{aid}">'
        f'<w:multiLevelType w:val="hybridMultilevel"/>{lvl_xml}</w:abstractNum>'
    )
    num = parse_xml(f'<w:num {nsdecls("w")} w:numId="{nid}"><w:abstractNumId w:val="{aid}"/></w:num>')
    abs_list = numbering.findall(qn("w:abstractNum"))
    if abs_list:
        abs_list[-1].addnext(abstract)
    else:
        numbering.insert(0, abstract)
    numbering.append(num)
    return nid


def _decimal_list(docx, prefix=""):
    """A decimal list; with prefix '7.4' the displayed number is '7.4.1, 7.4.2…'."""
    lvltext = f"{prefix}.%1" if prefix else "%1."
    lvl = (
        '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
        f'<w:lvlText w:val="{lvltext}"/><w:lvlJc w:val="left"/>'
        '<w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr></w:lvl>'
    )
    return _add_list_def(docx, lvl)


def _dash_bullet_list(docx):
    lvl = (
        '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/>'
        '<w:lvlText w:val="-"/><w:lvlJc w:val="left"/>'
        '<w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr>'
        f'<w:rPr><w:rFonts w:ascii="{BODY_FONT}" w:hAnsi="{BODY_FONT}" w:cs="{BODY_FONT}"/></w:rPr>'
        '</w:lvl>'
    )
    return _add_list_def(docx, lvl)


def _list_item(docx, num_id, text, ilvl=0):
    p = docx.add_paragraph()
    ppr = p._p.get_or_add_pPr()
    numpr = OxmlElement("w:numPr")
    il = OxmlElement("w:ilvl"); il.set(qn("w:val"), str(ilvl)); numpr.append(il)
    ni = OxmlElement("w:numId"); ni.set(qn("w:val"), str(num_id)); numpr.append(ni)
    ppr.append(numpr)
    p.paragraph_format.left_indent = Inches(0.4)
    if text:
        if _INLINE_MARKERS.search(text):
            _add_inline(p, text)
        else:
            _set_run_font(p.add_run(text))
    return p


# ── running header / footer ──────────────────────────────────────────────
def _build_header_footer(docx, doc, stamp=None):
    section = docx.sections[0]
    section.different_first_page_header_footer = False
    # header from top of page / footer from bottom — keep them close to the edge
    section.header_distance = Cm(0.1)
    section.footer_distance = Cm(0.1)
    section.top_margin = Cm(0.65)
    section.bottom_margin = Cm(1.3)

    header = section.header
    htbl = header.add_table(rows=1, cols=2, width=Inches(6.5))
    htbl.autofit = True
    lcell, rcell = htbl.rows[0].cells
    lp = lcell.paragraphs[0]
    if os.path.exists(LOGO_PATH):
        try:
            lp.add_run().add_picture(LOGO_PATH, height=Cm(1.96))  # width auto-scales (fixed ratio)
        except Exception:
            _set_run_font(lp.add_run("Lipmer"), size=12, bold=True)
    else:
        _set_run_font(lp.add_run("Lipmer"), size=12, bold=True)
    rp = rcell.paragraphs[0]
    rp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _set_run_font(
        rp.add_run(f"{doc.doc_number}\n{doc.title_en or ''}\nRev {doc.rev} · {doc.effective_date_raw or '-'}"),
        size=11,
    )
    for cell in (lcell, rcell):
        for p in cell.paragraphs:
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
    for p in header.paragraphs:
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1

    footer = section.footer
    fp = footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_run_font(fp.add_run(f"{doc.doc_number}  ·  Effective {doc.effective_date_raw or '-'}  ·  Page "), size=10)
    _field(fp, "PAGE")
    _set_run_font(fp.add_run(" of "), size=10)
    _field(fp, "NUMPAGES")
    if stamp:
        sp = footer.add_paragraph()
        sp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_run_font(sp.add_run(stamp), size=9)


def _add_watermark(docx, text):
    if not text:
        return
    p = docx.sections[0].header.add_paragraph()
    xml = (
        '<w:r %s><w:pict>'
        '<v:shape xmlns:v="urn:schemas-microsoft-com:vml" id="wm" type="#_x0000_t136" '
        'style="position:absolute;margin-left:0;margin-top:0;width:520pt;height:130pt;'
        'rotation:315;z-index:-1;mso-position-horizontal:center;'
        'mso-position-horizontal-relative:margin;mso-position-vertical:center;'
        'mso-position-vertical-relative:margin" fillcolor="#d0d0d0" stroked="f">'
        '<v:fill opacity=".5"/>'
        '<v:textpath style="font-family:&quot;Arial&quot;;font-size:1pt" string="%s"/>'
        '</v:shape></w:pict></w:r>' % (nsdecls("w"), text)
    )
    p._p.append(parse_xml(xml))


# ── table of contents (real field, pre-filled level-1 entries) ───────────
def _add_toc(docx, titles):
    """A real TOC field whose cached result already lists the level-1 sections, so it shows
    in Word and the in-app preview immediately (no update prompt). Right-click → Update Field
    in Word refreshes page numbers."""
    _para(docx, "สารบัญ (Table of Contents)", size=18, bold=True)
    p = docx.add_paragraph()

    def _run_with(child):
        r = p.add_run()
        _set_run_font(r)
        r._r.append(child)
        return r

    # dirty=true forces Word to recompute this (already-cached) field on open → page numbers
    b = OxmlElement("w:fldChar"); b.set(qn("w:fldCharType"), "begin"); b.set(qn("w:dirty"), "true")
    _run_with(b)
    instr = OxmlElement("w:instrText"); instr.set(qn("xml:space"), "preserve")
    instr.text = 'TOC \\o "1-1" \\h \\z \\u'  # level-1 sections only (1, 2, 3…)
    _run_with(instr)
    sep = OxmlElement("w:fldChar"); sep.set(qn("w:fldCharType"), "separate"); _run_with(sep)
    # cached result: one line per top-level section title
    for idx, title in enumerate(titles):
        r = p.add_run()
        _set_run_font(r)
        if idx > 0:
            r._r.append(OxmlElement("w:br"))
        r.add_text(title)
    e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), "end"); _run_with(e)
    docx.add_page_break()


def _add_static_toc(docx, titles):
    """A plain-text table of contents (no Word field). Used for the PDF build so headless
    LibreOffice renders it verbatim — no field recompute, no blank/garbled TOC, no prompt."""
    _para(docx, "สารบัญ (Table of Contents)", size=18, bold=True)
    for title in titles:
        p = docx.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.1)
        _set_run_font(p.add_run(title))
    docx.add_page_break()


def _set_update_fields(docx):
    """Ask Word/LibreOffice to refresh fields (TOC page numbers) when the file is opened."""
    settings = docx.settings.element
    el = OxmlElement("w:updateFields")
    el.set(qn("w:val"), "true")
    settings.insert(0, el)


# ── cover scaffold ───────────────────────────────────────────────────────
def _signer_names(doc, step_type):
    try:
        steps = doc.approval_steps.filter(type=step_type).order_by("step_order")
    except Exception:
        return []
    out = []
    for s in steps:
        if not s.approver:
            continue
        name = s.approver.get_full_name() or s.approver.username
        if s.signed_at:
            name += f" ({s.signed_at:%d/%m/%Y})"
        elif s.decision and s.decision != "pending":
            name += f" ({s.decision})"
        out.append(name)
    return out


def _meta_table(docx, rows):
    table = docx.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    for label, value in rows:
        cells = table.add_row().cells
        _set_run_font(cells[0].paragraphs[0].add_run(label), bold=True)
        _set_run_font(cells[1].paragraphs[0].add_run(value or ""))
    return table


def _add_scaffold(docx, doc, filled):
    def val(real, placeholder):
        return real if (filled and real) else (real or placeholder)

    _para(docx, f"{doc.title_en or '{document title}'} — {doc.title_th or '{ชื่อเอกสาร}'}",
          style="Title", size=24, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    _meta_table(docx, [
        ("รหัสเอกสาร (Doc No.)", doc.doc_number),
        ("Rev.", str(doc.rev)),
        ("วันที่มีผล (Effective)", val(doc.effective_date_raw, "{dd/mm/yyyy}")),
        ("Clause อ้างอิง", val(doc.clause, "{ISO clause}")),
        ("Standard", doc.get_standard_display() if hasattr(doc, "get_standard_display") else doc.standard),
    ])
    _para(docx)
    owner = (doc.owner.get_full_name() or doc.owner.username) if doc.owner else "{author}"
    reviewers = ", ".join(_signer_names(doc, "review")) if filled else ""
    approvers = ", ".join(_signer_names(doc, "approve")) if filled else ""
    _meta_table(docx, [
        ("จัดทำโดย (Prepared by)", owner),
        ("ทบทวนโดย (Reviewed by)", val(reviewers, "{reviewer}")),
        ("อนุมัติโดย (Approved by)", val(approvers, "{approver}")),
    ])

    _para(docx)  # 1 blank line of spacing before the distribution table
    # plain bold (not a Heading style) so it is not pulled into the Table of Contents
    _para(docx, "ตารางแจกจ่าย (Distribution)", size=16, bold=True)
    dist = docx.add_table(rows=1, cols=3)
    dist.style = "Table Grid"
    for c, t in zip(dist.rows[0].cells, ("สำเนาเลขที่", "ผู้ถือ", "สถานที่")):
        _set_run_font(c.paragraphs[0].add_run(t), bold=True)
    rows = list(doc.distribution_rows.all()) if filled else []
    if rows:
        for r in rows:
            cells = dist.add_row().cells
            for c, t in zip(cells, (r.copy_no or "", r.holder or "", r.location or "")):
                _set_run_font(c.paragraphs[0].add_run(t))
    else:
        cells = dist.add_row().cells
        for c, t in zip(cells, ("01", "{holder}", "{location}")):
            _set_run_font(c.paragraphs[0].add_run(t))


# ── special sections (auto-generated) ────────────────────────────────────
def _is_special(title):
    low = title.lower()
    if "revision history" in low or "ประวัติการแก้ไข" in low:
        return "revision"
    if "associated records" in low or "บันทึกที่เกี่ยวข้อง" in low or "records" in low or "บันทึก" in low:
        return "records"
    return None


def _emit_records(docx, doc, filled):
    """Associated Records — from selected references, else a 2-row blank standard table."""
    table = docx.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    for c, t in zip(table.rows[0].cells, ("รหัสเอกสาร", "ชื่อเอกสาร", "Retention Period")):
        _set_run_font(c.paragraphs[0].add_run(t), bold=True)
    refs = list(doc.references.all()) if filled else []
    if refs:
        for r in refs:
            cells = table.add_row().cells
            for c, t in zip(cells, (r.doc_number, r.title_en or r.title_th or "", "")):
                _set_run_font(c.paragraphs[0].add_run(t))
    else:
        for _ in range(2):
            table.add_row()  # 2 blank rows in the standard layout


def _emit_revision(docx, doc):
    """Revision History — always generated from versions, starting at rev 0."""
    table = docx.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    for c, t in zip(table.rows[0].cells, ("Rev.", "วันที่มีผล", "ผู้แก้ไข", "รายการเปลี่ยนแปลง")):
        _set_run_font(c.paragraphs[0].add_run(t), bold=True)
    owner = (doc.owner.get_full_name() or doc.owner.username) if doc.owner else ""
    versions = list(doc.versions.order_by("rev", "created_at")) if doc.pk else []
    seen = set()
    emitted = False
    for v in versions:
        if v.rev in seen:
            continue
        seen.add(v.rev)
        author = (v.author.get_full_name() or v.author.username) if getattr(v, "author", None) else owner
        summary = v.change_summary or ("Initial Issue" if v.rev == 0 else "")
        cells = table.add_row().cells
        for c, t in zip(cells, (str(v.rev), doc.effective_date_raw or "", author, summary)):
            _set_run_font(c.paragraphs[0].add_run(t))
        emitted = True
    if 0 not in seen:  # always guarantee a rev 0 row
        cells = table.add_row().cells
        for c, t in zip(cells, ("0", doc.effective_date_raw or "", owner, "Initial Issue")):
            _set_run_font(c.paragraphs[0].add_run(t))


# ── markdown body renderer ───────────────────────────────────────────────
_H2 = re.compile(r"^##\s+(.+?)\s*$")
_H3 = re.compile(r"^###\s+(.+?)\s*$")
_H4 = re.compile(r"^####\s+(.+?)\s*$")
_NUM = re.compile(r"^(\d+)\.\s+(.*)$")
_BULLET = re.compile(r"^[-*]\s+(.*)$")
_SUBBULLET = re.compile(r"^\s+[-*]\s+(.*)$")
_SECTION_PREFIX = re.compile(r"^(\d+(?:\.\d+)*)")
_ATTR = re.compile(r"^\s*\*.*\*\s*$")
_TASK = re.compile(r"^[-*]\s+\[([ xX])\]\s+(.*)$")
_BLOCKQUOTE = re.compile(r"^>\s?(.*)$")
_FENCE = re.compile(r"^\s*```")


def _strip_body(md):
    """Drop the cover block (ends at first '---') and trailing attribution; return body lines."""
    lines = md.replace("\r\n", "\n").split("\n")
    cut = None
    for i, ln in enumerate(lines):
        if ln.strip() == "---":
            cut = i + 1
            break
    if cut is None or cut > 25:
        cut = 0
        for i, ln in enumerate(lines):
            if _H2.match(ln):
                cut = i
                break
    body = lines[cut:]
    # NOTE: code fences (```) are kept so _render_body can render them as
    # monospace blocks (previously they were dropped).
    while body and (not body[-1].strip() or _ATTR.match(body[-1])):
        body.pop()
    return body


def _section_titles(doc):
    """Top-level section headings from the doc's content, else the type skeleton."""
    content = doc.current_version.content_text if (doc.current_version and doc.current_version.content_text) else ""
    if content:
        titles = [m.group(1) for m in (_H2.match(ln) for ln in _strip_body(content)) if m]
        if titles:
            return titles
    return SECTIONS.get(doc.doc_type, DEFAULT_SECTIONS)


def _table_widths(ncols, total=6.5):
    if ncols == 2:
        return [total * 0.30, total * 0.70]
    if ncols >= 3:
        first = total * 0.18
        rest = (total - first) / (ncols - 1)
        return [first] + [rest] * (ncols - 1)
    return [total / ncols] * ncols


def _emit_table(docx, rows):
    ncols = max(len(r) for r in rows)
    widths = _table_widths(ncols)
    table = docx.add_table(rows=0, cols=ncols)
    table.style = "Table Grid"
    table.autofit = False
    for ri, cells in enumerate(rows):
        row = table.add_row().cells
        for ci in range(ncols):
            text = cells[ci] if ci < len(cells) else ""
            para = row[ci].paragraphs[0]
            if ri > 0 and _INLINE_MARKERS.search(text):
                _add_inline(para, text)
            else:
                _set_run_font(para.add_run(text), bold=(ri == 0))
            row[ci].width = Inches(widths[ci])
    return table


def _render_body(docx, doc, body_lines):
    cur_prefix = ""       # current '### N.M' prefix for hierarchical numbering
    cur_list_id = None    # active list instance (reset on each heading → restart at 1)
    first_section = True
    i, n = 0, len(body_lines)
    while i < n:
        line = body_lines[i]
        stripped = line.strip()
        if not stripped or stripped == "---":
            i += 1
            continue

        m2 = _H2.match(line)
        if m2:
            if not first_section:
                docx.add_page_break()
            first_section = False
            title = _strip_inline_markers(m2.group(1))
            _para(docx, title, style="Heading 1", size=18, bold=True)
            cur_prefix, cur_list_id = "", None
            special = _is_special(title)
            if special:
                if special == "revision":
                    _emit_revision(docx, doc)
                else:
                    _emit_records(docx, doc, filled=True)
                # skip the document's own version of this section
                i += 1
                while i < n and not _H2.match(body_lines[i]):
                    i += 1
                continue
            i += 1
            continue

        m3 = _H3.match(line)
        if m3:
            title = _strip_inline_markers(m3.group(1))
            _para(docx, title, style="Heading 2", size=16, bold=True)
            pm = _SECTION_PREFIX.match(title)
            cur_prefix = pm.group(1) if pm else ""
            cur_list_id = None
            i += 1
            continue

        m4 = _H4.match(line)
        if m4:
            title = _strip_inline_markers(m4.group(1))
            _para(docx, title, style="Heading 3", size=14, bold=True)
            # H4 lists stay as plain 1./2. numbering (no deep N.M.K.L prefix)
            cur_prefix = ""
            cur_list_id = None
            i += 1
            continue

        # fenced code block ``` … ``` → verbatim monospace lines
        if _FENCE.match(line):
            i += 1
            while i < n and not _FENCE.match(body_lines[i]):
                p = docx.add_paragraph()
                p.paragraph_format.left_indent = Inches(0.3)
                _set_run_font(p.add_run(body_lines[i]), size=BODY_SIZE - 1, mono=True)
                i += 1
            i += 1  # consume closing fence
            cur_list_id = None
            continue

        # block math $$ … $$ (single or multi-line)
        if stripped.startswith("$$"):
            buf = [stripped[2:]]
            if stripped.endswith("$$") and len(stripped) > 4:
                buf = [stripped[2:-2]]
                i += 1
            else:
                i += 1
                while i < n and "$$" not in body_lines[i]:
                    buf.append(body_lines[i])
                    i += 1
                if i < n:
                    buf.append(body_lines[i].split("$$")[0])
                    i += 1
            expr = " ".join(s.strip() for s in buf if s.strip())
            mp = docx.add_paragraph()
            mp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _add_math(mp, expr)
            cur_list_id = None
            continue

        # blockquote > … (consecutive lines)
        mq = _BLOCKQUOTE.match(stripped)
        if mq:
            while i < n and _BLOCKQUOTE.match(body_lines[i].strip()):
                qtext = _BLOCKQUOTE.match(body_lines[i].strip()).group(1)
                p = docx.add_paragraph()
                p.paragraph_format.left_indent = Inches(0.4)
                if qtext.strip():
                    _add_inline(p, qtext, bold=None)
                i += 1
            cur_list_id = None
            continue

        # task list - [ ] / - [x]
        mt = _TASK.match(stripped)
        if mt:
            box = "☑" if mt.group(1).lower() == "x" else "☐"
            p = docx.add_paragraph(style="List Bullet")
            _set_run_font(p.add_run(box + " "))
            _add_inline(p, mt.group(2))
            i += 1
            cur_list_id = None
            continue

        if stripped.startswith("|"):
            rows = []
            while i < n and body_lines[i].strip().startswith("|"):
                cells = [c.strip() for c in body_lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                _emit_table(docx, rows)
            continue

        mn = _NUM.match(stripped)
        if mn:
            if cur_list_id is None:
                cur_list_id = _decimal_list(docx, cur_prefix)
            _list_item(docx, cur_list_id, mn.group(2))
            i += 1
            continue

        msb = _SUBBULLET.match(line)
        if msb:
            p = docx.add_paragraph(style="List Bullet 2")
            _add_inline(p, msb.group(1))
            i += 1
            continue

        mb = _BULLET.match(stripped)
        if mb:
            p = docx.add_paragraph(style="List Bullet")
            _add_inline(p, mb.group(1))
            i += 1
            continue

        _para(docx, stripped)
        i += 1


# ── template skeleton (authoring starters) ───────────────────────────────
def _render_template(docx, doc):
    titles = _section_titles(doc)
    for idx, title in enumerate(titles, start=1):
        if idx > 1:
            docx.add_page_break()
        _para(docx, title, style="Heading 1", size=18, bold=True)
        special = _is_special(title)
        if special == "revision":
            _emit_revision(docx, doc)
            continue
        if special == "records":
            _emit_records(docx, doc, filled=False)
            continue
        if idx < 3:
            _para(docx, "{…}")
            continue
        # generic section from §3: 3 deletable starters
        prefix = _SECTION_PREFIX.match(title)
        prefix = prefix.group(1) if prefix else ""
        nid = _decimal_list(docx, prefix)
        for _ in range(3):
            _list_item(docx, nid, "")
        _para(docx)
        bid = _dash_bullet_list(docx)
        for _ in range(3):
            _list_item(docx, bid, "")
        _para(docx)
        tbl = docx.add_table(rows=2, cols=2)
        tbl.style = "Table Grid"
        for r in tbl.rows:
            for c in r.cells:
                _set_run_font(c.paragraphs[0].add_run(""))


# ── public API ───────────────────────────────────────────────────────────
def build_docx(doc, filled: bool = False, stamp: str | None = None,
               version=None, watermark: str | None = None, for_pdf: bool = False) -> bytes:
    """filled=False → blank authoring template; filled=True → controlled document download.

    `version` overrides which DocumentVersion's content_text to render (default: current).
    `watermark` overrides the status watermark text (default: from doc.status).
    `for_pdf=True` bakes a STATIC table of contents and omits <w:updateFields>, so headless
    LibreOffice (which never refreshes fields) renders a clean PDF that matches Word —
    no 'accept update' prompt and no blank/garbled TOC."""
    docx = DocxDocument()
    docx.styles["Normal"].font.name = BODY_FONT
    docx.styles["Normal"].font.size = Pt(BODY_SIZE)

    ver = version or doc.current_version
    wm = watermark if watermark is not None else WATERMARK.get(doc.status, "")

    _build_header_footer(docx, doc, stamp=stamp)
    _add_watermark(docx, wm)
    _add_scaffold(docx, doc, filled)

    docx.add_page_break()
    if for_pdf:
        _add_static_toc(docx, _section_titles(doc))
    else:
        _add_toc(docx, _section_titles(doc))

    content = ver.content_text if (ver and ver.content_text) else ""
    if filled and content:
        _render_body(docx, doc, _strip_body(content))
    else:
        _render_template(docx, doc)

    if not for_pdf:
        _set_update_fields(docx)  # Word updates the TOC page numbers on open (user clicks Yes)
    buf = io.BytesIO()
    docx.save(buf)
    return buf.getvalue()


# ── live-value patcher for uploaded .docx ────────────────────────────────
# rev1+ documents are uploaded as .docx (not re-rendered from markdown), so their
# cover/header carry whatever values the author typed — usually frozen from the rev
# they downloaded. On publish we overwrite the controlled fields with the live DB
# values so reviewer/approver/rev/effective date always reflect this revision.

# cover meta-table is "label | value"; match the right cell by its (stable) Thai label.
def _cover_value_for(label_text, doc):
    lt = label_text.strip()
    if lt.startswith("Rev"):
        return str(doc.rev)
    if "วันที่มีผล" in lt or "Effective" in lt:
        return doc.effective_date_raw or ""
    if "Clause" in lt:
        return doc.clause or ""
    if "จัดทำโดย" in lt or "Prepared by" in lt:
        return (doc.owner.get_full_name() or doc.owner.username) if doc.owner else ""
    if "ทบทวนโดย" in lt or "Reviewed by" in lt:
        return ", ".join(_signer_names(doc, "review"))
    if "อนุมัติโดย" in lt or "Approved by" in lt:
        return ", ".join(_signer_names(doc, "approve"))
    return None


def _set_cell_text(cell, text):
    """Replace a cell's text, keeping the first run's formatting."""
    p = cell.paragraphs[0]
    if p.runs:
        p.runs[0].text = text
        for extra in p.runs[1:]:
            extra.text = ""
    else:
        _set_run_font(p.add_run(text))


def _patch_cover_tables(docx, doc):
    for table in docx.tables:
        for row in table.rows:
            if len(row.cells) != 2:
                continue
            label = row.cells[0].text
            value = _cover_value_for(label, doc)
            # only fill controlled fields that resolve to a real (non-empty) value
            if value:
                _set_cell_text(row.cells[1], value)


# header/footer carry rev + effective date inside a sentence — regex-replace in place.
_HDR_REV = re.compile(r"Rev\s+\S+")
_EFF = re.compile(r"(Effective\s+)\S+")


def _patch_runs(paragraphs, doc):
    for p in paragraphs:
        for run in p.runs:
            t = run.text
            if "Rev " in t:
                t = _HDR_REV.sub(f"Rev {doc.rev}", t)
            if "Effective" in t:
                t = _EFF.sub(rf"\g<1>{doc.effective_date_raw or '-'}", t)
            if t != run.text:
                run.text = t


def _patch_header_footer(docx, doc):
    for section in docx.sections:
        for hf in (section.header, section.footer):
            _patch_runs(hf.paragraphs, doc)
            for table in hf.tables:
                for row in table.rows:
                    for cell in row.cells:
                        _patch_runs(cell.paragraphs, doc)


# ── revision-history + associated-records table sync ─────────────────────
def _table_header_labels(table):
    if not table.rows:
        return []
    return [c.text.strip() for c in table.rows[0].cells]


def _find_table(docx, must_contain):
    """Return the first table whose header row contains all the given labels."""
    for table in docx.tables:
        labels = " ".join(_table_header_labels(table))
        if all(token in labels for token in must_contain):
            return table
    return None


def _append_revision_row(docx, doc):
    """Add a row for the current rev to the Revision History table if absent."""
    table = _find_table(docx, ["Rev.", "รายการเปลี่ยนแปลง"])
    if table is None:
        return
    rev = str(doc.rev)
    # skip if a row already starts with this rev number (avoid duplicates on re-publish)
    for row in table.rows[1:]:
        if row.cells[0].text.strip() == rev:
            return
    version = doc.current_version
    author = ""
    if version and getattr(version, "author", None):
        author = version.author.get_full_name() or version.author.username
    elif doc.owner:
        author = doc.owner.get_full_name() or doc.owner.username
    summary = (version.change_summary if version else "") or (
        "Initial Issue" if doc.rev == 0 else "Revised"
    )
    cells = table.add_row().cells
    for c, t in zip(cells, (rev, doc.effective_date_raw or "", author, summary)):
        _set_run_font(c.paragraphs[0].add_run(t))


def _sync_associated_records(docx, doc):
    """Rewrite the Associated Records table body from the doc's selected references."""
    refs = list(doc.references.all())
    if not refs:
        return
    table = _find_table(docx, ["รหัสเอกสาร", "ชื่อเอกสาร"])
    # avoid clobbering the distribution table (3 cols but different headers handled by tokens)
    if table is None:
        return
    # clear existing body rows, keep the header
    for row in table.rows[1:]:
        row._element.getparent().remove(row._element)
    for r in refs:
        cells = table.add_row().cells
        vals = (r.doc_number, r.title_en or r.title_th or "", "")
        for c, t in zip(cells, vals):
            _set_run_font(c.paragraphs[0].add_run(t))


def patch_uploaded_docx(doc, docx_bytes: bytes) -> bytes:
    """Return uploaded .docx bytes with controlled cover/header fields overwritten
    by live DB values (rev, effective date, clause, prepared/reviewed/approved by),
    the current revision appended to the Revision History table, and the Associated
    Records table synced to the document's selected references."""
    try:
        docx = DocxDocument(io.BytesIO(docx_bytes))
        _patch_cover_tables(docx, doc)
        _patch_header_footer(docx, doc)
        _append_revision_row(docx, doc)
        _sync_associated_records(docx, doc)
        buf = io.BytesIO()
        docx.save(buf)
        return buf.getvalue()
    except Exception:
        # never block a publish on a formatting patch — fall back to the original file
        return docx_bytes


# Helper run via python3-uno: open the docx, refresh fields + update all indexes (so the
# Table of Contents gets real page numbers), then export PDF. Headless LibreOffice does not
# refresh fields during a plain --convert-to, so we drive it through UNO instead.
_UNO_CONVERT = r'''
import sys, os, time, subprocess
# python3-uno installs uno.py under the system dist-packages; make it importable
for p in ("/usr/lib/python3/dist-packages", "/usr/lib/libreoffice/program"):
    if p not in sys.path:
        sys.path.append(p)
os.environ.setdefault("URE_BOOTSTRAP",
                      "vnd.sun.star.pathname:/usr/lib/libreoffice/program/fundamentalrc")
import uno
from com.sun.star.beans import PropertyValue

src, out, profile = sys.argv[1], sys.argv[2], sys.argv[3]
soffice = sys.argv[4]
pipe = "dms_lo_" + str(os.getpid())
proc = subprocess.Popen([
    soffice, "--headless", "--invisible", "--nologo", "--nofirststartwizard",
    "--norestore", "--nodefault",
    "--accept=pipe,name=" + pipe + ";urp;",
    "-env:UserInstallation=file://" + profile,
])
ctx = None
local = uno.getComponentContext()
resolver = local.ServiceManager.createInstanceWithContext(
    "com.sun.star.bridge.UnoUrlResolver", local)
for _ in range(60):
    try:
        ctx = resolver.resolve(
            "uno:pipe,name=" + pipe + ";urp;StarOffice.ComponentContext")
        break
    except Exception:
        time.sleep(0.5)
if ctx is None:
    proc.terminate(); sys.exit(2)
smgr = ctx.ServiceManager
desktop = smgr.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)

def mkprop(name, value):
    p = PropertyValue(); p.Name = name; p.Value = value; return p

doc = desktop.loadComponentFromURL(
    uno.systemPathToFileUrl(src), "_blank", 0,
    (mkprop("Hidden", True), mkprop("ReadOnly", False)))
try:
    doc.getTextFields().refresh()
except Exception:
    pass
try:
    idx = doc.getDocumentIndexes()
    for i in range(idx.getCount()):
        idx.getByIndex(i).update()
except Exception:
    pass
# UNO regenerates TOC entries using LibreOffice's "Contents N" paragraph styles whose
# font is NOT our Angsana New — force the document font onto those styles + the index
# title style so the rendered TOC matches the rest of the document.
FONT = "Angsana New"
TOC_SIZE = 16.0
try:
    fam = doc.getStyleFamilies().getByName("ParagraphStyles")
    for j in range(fam.getCount()):
        st = fam.getByIndex(j)
        nm = st.Name
        if nm.startswith("Contents") or nm in ("Index Heading", "Table of Contents Heading"):
            for prop in ("CharFontName", "CharFontNameAsian", "CharFontNameComplex"):
                try:
                    st.setPropertyValue(prop, FONT)
                except Exception:
                    pass
            for prop in ("CharHeight", "CharHeightAsian", "CharHeightComplex"):
                try:
                    st.setPropertyValue(prop, TOC_SIZE)
                except Exception:
                    pass
except Exception:
    pass
# also set the font directly on every run inside each index (covers entries that carry
# direct character formatting from the update)
try:
    idx = doc.getDocumentIndexes()
    for i in range(idx.getCount()):
        anchor = idx.getByIndex(i).getAnchor()
        en = anchor.getText().createEnumeration()
        while en.hasMoreElements():
            par = en.nextElement()
            if par.supportsService("com.sun.star.text.Paragraph"):
                pe = par.createEnumeration()
                while pe.hasMoreElements():
                    run = pe.nextElement()
                    for prop in ("CharFontName", "CharFontNameAsian", "CharFontNameComplex"):
                        try:
                            run.setPropertyValue(prop, FONT)
                        except Exception:
                            pass
                    for prop in ("CharHeight", "CharHeightAsian", "CharHeightComplex"):
                        try:
                            run.setPropertyValue(prop, TOC_SIZE)
                        except Exception:
                            pass
except Exception:
    pass
try:
    doc.refresh()
except Exception:
    pass
doc.storeToURL(uno.systemPathToFileUrl(out), (mkprop("FilterName", "writer_pdf_Export"),))
doc.close(False)
try:
    desktop.terminate()
except Exception:
    pass
proc.wait(timeout=30)
'''


def _stamp_watermark(pdf_bytes: bytes, text: str) -> bytes:
    """Overlay a diagonal grey watermark on every page of the PDF.

    LibreOffice drops the VML WordArt watermark baked into the .docx header on PDF
    export, so we re-apply it here as a real PDF overlay (reportlab + pypdf). This keeps
    the status-driven watermark text (CONTROLLED COPY / DRAFT / OBSOLETE / SUPERSEDED…)
    visible on the downloaded PDF exactly as intended."""
    if not text:
        return pdf_bytes
    try:
        from pypdf import PdfReader, PdfWriter
        from reportlab.pdfgen import canvas
        from reportlab.lib.colors import Color
    except Exception:
        return pdf_bytes  # libs missing → return un-stamped rather than failing the download

    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    for page in reader.pages:
        w = float(page.mediabox.width)
        h = float(page.mediabox.height)
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(w, h))
        c.saveState()
        c.translate(w / 2.0, h / 2.0)
        c.rotate(45)
        # auto-size to fit the page diagonal; light grey, semi-transparent
        size = max(24, int(min(w, h) / max(6, len(text)) * 1.6))
        c.setFont("Helvetica-Bold", size)
        c.setFillColor(Color(0.6, 0.6, 0.6, alpha=0.30))
        c.drawCentredString(0, -size / 3.0, text)
        c.restoreState()
        c.save()
        buf.seek(0)
        overlay = PdfReader(buf).pages[0]
        page.merge_page(overlay)
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def to_pdf(docx_bytes: bytes, watermark: str | None = None) -> bytes:
    """Convert .docx → PDF via LibreOffice, updating fields/TOC first (real page numbers).

    Uses python3-uno to refresh the Table of Contents so the PDF matches Word after an
    'update fields'. Falls back to a plain headless convert if UNO is unavailable.
    `watermark` stamps a diagonal status mark on every page (LibreOffice drops the docx
    header watermark on export, so it is re-applied here)."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice (soffice) is not installed.")
    tmp = tempfile.mkdtemp()
    try:
        src = os.path.join(tmp, "doc.docx")
        out = os.path.join(tmp, "doc.pdf")
        profile = os.path.join(tmp, "louser")
        with open(src, "wb") as f:
            f.write(docx_bytes)
        env = {**os.environ, "HOME": tmp}
        # try the UNO path (updates TOC page numbers)
        script = os.path.join(tmp, "_uno_convert.py")
        with open(script, "w") as f:
            f.write(_UNO_CONVERT)
        try:
            subprocess.run(
                ["python3", script, src, out, profile, soffice],
                check=True, capture_output=True, timeout=180, env=env,
            )
        except Exception:
            pass
        if not os.path.exists(out):
            # fallback: plain convert (TOC keeps its cached/static result, no page numbers)
            subprocess.run(
                [soffice, "--headless", "--nologo", "--nofirststartwizard",
                 "--convert-to", "pdf", "--outdir", tmp, src],
                check=True, capture_output=True, timeout=120, env=env,
            )
        with open(out, "rb") as f:
            pdf = f.read()
        return _stamp_watermark(pdf, watermark)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def embed_thumbnail(docx_bytes: bytes) -> bytes:
    """Inject a first-page JPEG preview into the docx so Explorer shows it as an icon."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return docx_bytes
    tmp = tempfile.mkdtemp()
    try:
        src = os.path.join(tmp, "doc.docx")
        with open(src, "wb") as f:
            f.write(docx_bytes)
        subprocess.run(
            [soffice, "--headless", "--convert-to",
             "jpg:writer_jpg_Export:{\"PixelWidth\":{\"type\":\"long\",\"value\":\"600\"}}",
             "--outdir", tmp, src],
            check=True, capture_output=True, timeout=120, env={**os.environ, "HOME": tmp},
        )
        jpg = os.path.join(tmp, "doc.jpg")
        if not os.path.exists(jpg):
            return docx_bytes
        with open(jpg, "rb") as f:
            thumb = f.read()
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zin, \
                zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.namelist():
                data = zin.read(item)
                if item == "[Content_Types].xml" and b'Extension="jpeg"' not in data:
                    data = data.replace(
                        b"</Types>",
                        b'<Default Extension="jpeg" ContentType="image/jpeg"/></Types>',
                    )
                elif item == "_rels/.rels" and b"thumbnail" not in data:
                    data = data.replace(
                        b"</Relationships>",
                        b'<Relationship Id="rIdThumb" '
                        b'Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail" '
                        b'Target="docProps/thumbnail.jpeg"/></Relationships>',
                    )
                zout.writestr(item, data)
            zout.writestr("docProps/thumbnail.jpeg", thumb)
        return out.getvalue()
    except Exception:
        return docx_bytes
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
