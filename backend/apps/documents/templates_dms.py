"""
Generic controlled-document templates per document type.

`build_template(doc)` returns a markdown template prefilled with the document's metadata;
any unknown field is left as a {placeholder} for the author to complete. These are the
"general templates" — keep/extend them here; they can be reformatted to docx/pdf later
(see the docx note in the project docs).
"""

# Ordered section titles per document type (ISO-style controlled documents).
SECTIONS = {
    "QM": [
        "1. Quality Policy", "2. Quality Objectives", "3. Scope", "4. Organization",
        "5. References", "6. Document Control", "7. Process Overview",
        "8. Responsibilities", "9. Associated Records", "10. Revision History",
    ],
    "SOP": [
        "1. Purpose", "2. Scope", "3. Definitions & Abbreviations", "4. Responsibilities",
        "5. Procedure", "6. Health & Safety", "7. References", "8. Acceptance Criteria",
        "9. Associated Records", "10. Revision History",
    ],
    "WI": [
        "1. Purpose", "2. Scope", "3. Equipment & Materials", "4. Pre-checks",
        "5. Step-by-step Instructions", "6. Precautions", "7. Records",
        "8. References", "9. Associated Records", "10. Revision History",
    ],
    "TM": [
        "1. Principle", "2. Scope", "3. Apparatus & Reagents", "4. Sample Preparation",
        "5. Procedure", "6. Calculation", "7. Quality Control", "8. Acceptance Criteria",
        "9. Associated Records", "10. Revision History",
    ],
    "TMV": [
        "1. Objective", "2. Scope", "3. Method Summary", "4. Validation Parameters",
        "5. Results (LOD/LOQ/Linearity/Accuracy/Precision)", "6. Measurement Uncertainty",
        "7. Conclusion", "8. References", "9. Associated Records", "10. Revision History",
    ],
    "FM": [
        "1. Form Header", "2. Fields", "3. Instructions for Use",
        "9. Associated Records", "10. Revision History",
    ],
}
DEFAULT_SECTIONS = SECTIONS["SOP"]


def build_template(doc) -> str:
    sections = SECTIONS.get(doc.doc_type, DEFAULT_SECTIONS)
    refs = list(doc.references.all())
    ref_lines = (
        "\n".join(f"- {r.doc_number} — {r.title_en}" for r in refs)
        if refs else "- {list associated records / referenced documents}"
    )
    lines = [
        f"# {doc.title_en or '{document title}'} — {doc.title_th or '{ชื่อเอกสาร}'}",
        "",
        f"**รหัสเอกสาร:** {doc.doc_number} | **Rev.:** {doc.rev} "
        f"| **วันที่มีผล:** {doc.effective_date_raw or '{dd/mm/yyyy}'}",
        f"**จัดทำโดย:** {doc.owner.username if doc.owner else '{author}'} "
        "| **ทบทวนโดย:** {reviewer} | **อนุมัติโดย:** {approver}",
        f"**Clause อ้างอิง:** {doc.clause or '{ISO clause}'} "
        f"| **Standard:** {doc.standard}",
        "**หน้า:** Page 1 of 1",
        "",
        "---",
        "",
    ]
    for title in sections:
        lines.append(f"## {title}")
        if title.startswith("9."):  # Associated Records — prefill from references
            lines.append(ref_lines)
        else:
            lines.append("{...}")
        lines.append("")
    if doc.description:
        lines.insert(9, f"> Scope/description: {doc.description}\n")
    return "\n".join(lines)
