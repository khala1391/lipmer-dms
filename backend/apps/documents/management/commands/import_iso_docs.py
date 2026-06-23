"""
Import the existing ISO controlled documents (ISO/<STANDARD>/<TYPE>/<CODE>.md) into the DMS,
preserving the original document codes, Rev., effective date (Buddhist year), EN/TH titles,
clause and SOP references. Idempotent: matches on doc_number.

Usage:
    python manage.py import_iso_docs --source /iso_source
    python manage.py import_iso_docs --source /iso_source --standard ISO17025
"""
import hashlib
import os
import re
from datetime import date

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

from apps.accounts.models import Role
from apps.documents.models import (
    AccessControlEntry,
    Category,
    Document,
    DocumentVersion,
)

User = get_user_model()

CORP_TYPES = {"POL", "MAN", "REG", "BYL", "ANN", "ORD", "MEMO", "CIR", "CTR", "APV", "MOM", "POA"}
VALID_STANDARDS = {"ISO9001", "ISO14001", "ISO17025", "ISO45001", "CORP"}
VALID_TYPES = {"QM", "SOP", "TM", "TMV", "WI", "FM", "QMS", "DOC"} | CORP_TYPES
# Controlled-document code prefixes (the QMS narrative folder is intentionally excluded).
CONTROLLED_TYPES = {"QM", "SOP", "TM", "TMV", "WI", "FM", "DOC"} | CORP_TYPES
STANDARD_NAMES = {
    "ISO9001": "ISO 9001:2015", "ISO14001": "ISO 14001:2015",
    "ISO17025": "ISO/IEC 17025:2017", "ISO45001": "ISO 45001:2018",
    "CORP": "Corporate Documents",
}

# header field patterns (Thai labels used in the source docs)
RE_REV = re.compile(r"Rev\.?\s*[:：]?\s*\**\s*(\d+)", re.IGNORECASE)
RE_EFF = re.compile(r"วันที่มีผล\D*?(\d{1,2}/\d{1,2}/\d{4})")
RE_CLAUSE = re.compile(r"Clause\s*อ้างอิง[:：]?\s*\**\s*([^\|\n]+)")
RE_SOP = re.compile(r"SOP\s*อ้างอิง[:：]?\s*\**\s*([^\|\n]+)")


def parse_code(filename):
    """SOP-QMS-001 -> (type=SOP, area=QMS, seq=1). FM-001 -> (FM, '', 1). QM-001 -> (QM,'',1)."""
    base = os.path.splitext(filename)[0]
    parts = base.split("-")
    doc_type = parts[0].upper()
    seq = 1
    area = ""
    nums = [p for p in parts if p.isdigit()]
    if nums:
        seq = int(nums[-1])
    middle = [p for p in parts[1:] if not p.isdigit()]
    if middle:
        area = middle[0].upper()
    return base, doc_type, area, seq


def parse_titles(text):
    """First H1 '# EN — TH' -> (en, th)."""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("# "):
            h = line[2:].strip()
            for sep in ["—", " - ", "–", "|"]:
                if sep in h:
                    en, th = h.split(sep, 1)
                    return en.strip(), th.strip()
            return h, ""
    return "", ""


def parse_buddhist_date(raw):
    """11/05/2569 -> date(2026,5,11). Returns None if unparseable."""
    try:
        d, m, y = (int(x) for x in raw.split("/"))
        if y > 2400:  # Buddhist era
            y -= 543
        return date(y, m, d)
    except Exception:
        return None


class Command(BaseCommand):
    help = "Import existing ISO controlled documents into the DMS."

    def add_arguments(self, parser):
        parser.add_argument("--source", default=getattr(settings, "ISO_SOURCE_DIR", "/iso_source"))
        parser.add_argument("--standard", default=None, help="Limit to one standard (e.g. ISO17025)")

    def handle(self, *args, **options):
        source = options["source"]
        only_standard = options["standard"]
        if not os.path.isdir(source):
            self.stderr.write(self.style.ERROR(f"Source not found: {source}"))
            return

        owner = User.objects.filter(username="doc.controller").first() or \
            User.objects.filter(is_superuser=True).first()
        if owner is None:
            self.stderr.write(self.style.ERROR("No owner user found. Run seed_data first."))
            return
        reader_role = Role.objects.filter(name="Reader").first()

        imported, skipped = 0, 0
        for standard in sorted(os.listdir(source)):
            if standard not in VALID_STANDARDS:
                continue
            if only_standard and standard != only_standard:
                continue
            std_dir = os.path.join(source, standard)
            if not os.path.isdir(std_dir):
                continue
            for doc_type in sorted(os.listdir(std_dir)):
                type_dir = os.path.join(std_dir, doc_type)
                if not os.path.isdir(type_dir) or doc_type.upper() not in VALID_TYPES:
                    continue
                for fn in sorted(os.listdir(type_dir)):
                    if not fn.endswith(".md"):
                        continue
                    path = os.path.join(type_dir, fn)
                    if self._import_file(path, standard, doc_type.upper(), owner, reader_role):
                        imported += 1
                    else:
                        skipped += 1

        self.stdout.write(self.style.SUCCESS(f"Imported {imported}, skipped {skipped}."))

    def _import_file(self, path, standard, type_dir_name, owner, reader_role):
        fn = os.path.basename(path)
        doc_number, doc_type, area, seq = parse_code(fn)
        # Only ingest properly-coded controlled documents (QM/SOP/TM/TMV/WI/FM/DOC-*).
        # Narrative/explainer markdown in QMS/ folders is skipped.
        if doc_type not in CONTROLLED_TYPES:
            return False
        if Document.objects.filter(doc_number=doc_number, standard=standard).exists():
            return False

        with open(path, encoding="utf-8") as f:
            text = f.read()

        title_en, title_th = parse_titles(text)
        rev_m = RE_REV.search(text)
        rev = int(rev_m.group(1)) if rev_m else 0
        eff_m = RE_EFF.search(text)
        eff_raw = eff_m.group(1) if eff_m else ""
        eff_date = parse_buddhist_date(eff_raw) if eff_raw else None
        clause_m = RE_CLAUSE.search(text)
        clause = clause_m.group(1).strip().strip("*").strip() if clause_m else ""
        sop_m = RE_SOP.search(text)
        sop_ref = sop_m.group(1).strip().strip("*").strip() if sop_m else ""

        category = self._ensure_category(standard, doc_type, area, reader_role)

        doc = Document.objects.create(
            doc_number=doc_number[:50], standard=standard, doc_type=doc_type,
            area=area[:20], seq=seq,
            title_en=(title_en or doc_number)[:300], title_th=title_th[:300],
            clause=clause[:40], sop_ref=sop_ref[:120], category=category, owner=owner,
            status="published", rev=rev,
            effective_date=eff_date, effective_date_raw=eff_raw,
            source_path=path,
        )
        version = DocumentVersion.objects.create(
            document=doc, version_label=f"{max(rev,1)}.0", major=max(rev, 1), minor=0, rev=rev,
            file_name=fn, file_type="md", content_text=text,
            file_size=len(text.encode("utf-8")),
            file_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            change_summary="Imported from existing ISO document set.",
            author=owner, is_immutable=True,
        )
        version.file.save(fn, ContentFile(text.encode("utf-8")), save=True)
        doc.current_version = version
        doc.save(update_fields=["current_version"])
        return True

    def _ensure_category(self, standard, doc_type, area, reader_role):
        # Standard root
        root, _ = Category.objects.get_or_create(
            standard=standard, path=standard,
            defaults={"name": STANDARD_NAMES.get(standard, standard), "code": standard},
        )
        # DocType level
        type_path = f"{standard}/{doc_type}"
        type_cat, _ = Category.objects.get_or_create(
            standard=standard, path=type_path,
            defaults={"name": doc_type, "code": doc_type, "parent": root},
        )
        leaf = type_cat
        if area:
            area_path = f"{standard}/{doc_type}/{area}"
            leaf, _ = Category.objects.get_or_create(
                standard=standard, path=area_path,
                defaults={"name": f"{doc_type}-{area}", "code": area, "parent": type_cat},
            )
        # Grant default ACE per role on the standard root (inherited by all docs)
        # Permission hierarchy: read < download < edit < review < approve < manage
        _DEFAULT_ROLE_PERMS = {
            "Reader":             "read",
            "Author":             "edit",
            "Reviewer":           "review",
            "Approver":           "approve",
            "DocumentController": "manage",
            "Administrator":      "manage",
        }
        for role_name, perm in _DEFAULT_ROLE_PERMS.items():
            role_obj = Role.objects.filter(name=role_name).first()
            if role_obj:
                AccessControlEntry.objects.get_or_create(
                    category=root, role=role_obj, permission=perm,
                )
        return leaf
