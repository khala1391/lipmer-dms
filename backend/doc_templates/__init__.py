"""Central controlled-document templates (as code), kept separate from the app.

`build_docx(doc)` renders a .docx template matching the example layout
(DMS/WI-CAL-001_document name.docx): a header line, prepared/reviewed/approved signature
tables, a distribution table, numbered sections per document type, and a references section.
Unknown fields are left as {placeholders} for the author to complete.

This is the single place to revise the template format later.
"""
from .docx_builder import (
    SECTIONS, build_docx, embed_thumbnail, patch_uploaded_docx, to_pdf,
)

__all__ = ["build_docx", "SECTIONS", "to_pdf", "embed_thumbnail", "patch_uploaded_docx"]
