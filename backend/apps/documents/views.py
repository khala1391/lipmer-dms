import hashlib
import json
import os
import re
from datetime import timedelta

import django_filters
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db.models import Q
from django.http import FileResponse
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, permission_classes as perm_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    AccessControlEntry,
    ActionPlanItem,
    ApprovalStep,
    AuditLog,
    Category,
    Clause,
    Document,
    DocumentVersion,
    NotificationSetting,
    ReadAcknowledgement,
    ReportSetting,
    ResponsibleParty,
    SavedSearch,
    Tag,
)
from .serializers import (
    AccessControlEntrySerializer,
    ActionPlanItemSerializer,
    NotificationSettingSerializer,
    ReportSettingSerializer,
    ResponsiblePartySerializer,
    ApprovalStepSerializer,
    AuditLogSerializer,
    CategorySerializer,
    ClauseSerializer,
    DocumentDetailSerializer,
    DocumentListSerializer,
    AccessRequestSerializer,
    DocumentVersionSerializer,
    SavedSearchSerializer,
)
from doc_templates import build_docx, embed_thumbnail, to_pdf
from .models import AccessRequest
from . import services

User = get_user_model()


# A checkout held this long by someone else is treated as stale and auto-released
# when another editor tries to check the document out.
CHECKOUT_EXPIRY_HOURS = 24

STANDARD_NAMES = {
    "ISO9001": "ISO 9001:2015", "ISO14001": "ISO 14001:2015",
    "ISO17025": "ISO/IEC 17025:2017", "ISO45001": "ISO 45001:2018",
    "CORP": "Corporate Documents",
}


def _ensure_category(standard, doc_type, area):
    """Get or create the Standard -> DocType -> Area category tree; return the leaf."""
    root, _ = Category.objects.get_or_create(
        standard=standard, path=standard,
        defaults={"name": STANDARD_NAMES.get(standard, standard), "code": standard},
    )
    type_path = f"{standard}/{doc_type}"
    type_cat, _ = Category.objects.get_or_create(
        standard=standard, path=type_path,
        defaults={"name": doc_type, "code": doc_type, "parent": root},
    )
    if not area:
        return type_cat
    area_path = f"{standard}/{doc_type}/{area}"
    leaf, _ = Category.objects.get_or_create(
        standard=standard, path=area_path,
        defaults={"name": f"{doc_type}-{area}", "code": area, "parent": type_cat},
    )
    return leaf


def _next_doc_number(standard, doc_type, area):
    prefix = f"{doc_type}-{area}-" if area else f"{doc_type}-"
    existing = Document.objects.filter(
        standard=standard, doc_number__startswith=prefix
    ).values_list("doc_number", flat=True)
    max_seq = 0
    for code in existing:
        tail = code.rsplit("-", 1)[-1]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return f"{prefix}{max_seq + 1:03d}", max_seq + 1


def _markdown_text(filename, data):
    """Markdown body for the docx renderer. Only text formats carry markdown;
    a .docx is already-rendered and must NOT feed the markdown renderer."""
    if filename.lower().endswith((".md", ".txt")):
        return data.decode("utf-8", errors="ignore")
    return ""


def _diff_text(filename, data):
    """Readable plain text for version compare / search — works for any format."""
    name = filename.lower()
    if name.endswith((".md", ".txt")):
        return data.decode("utf-8", errors="ignore")
    if name.endswith(".docx"):
        try:
            import io
            import mammoth
            result = mammoth.extract_raw_text(io.BytesIO(data))
            return result.value or ""
        except Exception:
            return ""
    return ""


def _version_is_uploaded_docx(version):
    """True when the version's stored file is a real .docx the user uploaded.
    Such files are already fully-formatted controlled documents and must be served
    verbatim — NOT re-rendered from markdown (which would replace them with the
    template skeleton, since a .docx carries no markdown in content_text)."""
    return bool(
        version
        and version.file
        and (version.file_type or "").lower() == "docx"
    )


def _controlled_docx_bytes(doc, filled=True, stamp=None, for_pdf=False):
    """Return the controlled document as .docx bytes.

    rev0 is authored in markdown → render via build_docx. rev1+ are uploaded .docx
    files → serve the stored file verbatim so the user's content is preserved.
    `for_pdf=True` makes the markdown-rendered docx PDF-safe (static TOC, no field
    recompute) so headless LibreOffice produces a clean PDF.
    """
    version = doc.current_version
    if _version_is_uploaded_docx(version):
        with version.file.open("rb") as fh:
            return fh.read()
    return build_docx(doc, filled=filled, stamp=stamp, for_pdf=for_pdf)


def _save_version(document, author, file_obj, change_summary, bump="minor"):
    """Create a new (mutable) version from an uploaded file."""
    cur = document.current_version
    if bump == "minor":
        major = cur.major if cur else 0
        minor = (cur.minor if cur else 0) + 1
    else:
        major = (cur.major if cur else 0) + 1
        minor = 0
    data = file_obj.read()
    version = DocumentVersion.objects.create(
        document=document,
        version_label=f"{major}.{minor}",
        major=major, minor=minor, rev=document.rev,
        file_name=file_obj.name,
        file_type=os.path.splitext(file_obj.name)[1].lstrip(".").lower(),
        file_size=len(data),
        file_hash=hashlib.sha256(data).hexdigest(),
        content_text=_markdown_text(file_obj.name, data),
        diff_text=_diff_text(file_obj.name, data),
        change_summary=change_summary,
        author=author,
    )
    version.file.save(file_obj.name, ContentFile(data), save=True)
    return version


def catalog_documents(user):
    """Every document's metadata, for discovery. Any authenticated user may browse
    the catalog (so they can find a document and request access); content/downloads
    stay gated by ACL elsewhere."""
    return Document.objects.select_related("category", "owner", "current_version")


def readable_document_ids(user):
    """Set of document ids the user can actually read (for badging the catalog)."""
    return set(acl_visible_documents(user).values_list("id", flat=True))


def acl_visible_documents(user):
    qs = Document.objects.select_related("category", "owner", "current_version")
    if user.is_superuser or "Administrator" in user.role_names():
        return qs
    role_ids = list(user.roles.values_list("id", flat=True))
    # Any ACE (read, download, edit, review, approve, manage) grants visibility.
    entries = AccessControlEntry.objects.filter(
        Q(user=user) | Q(role_id__in=role_ids)
    ).select_related("category")
    doc_ids = set()
    cond = Q(owner=user)
    for e in entries:
        if e.document_id:
            doc_ids.add(e.document_id)
        elif e.category:
            # category grant is inherited by the category and all descendants (materialized path)
            cond |= Q(category__path__startswith=e.category.path)
    if doc_ids:
        cond |= Q(id__in=doc_ids)
    # anyone assigned a review/approval step can view that document
    cond |= Q(approval_steps__approver=user)
    return qs.filter(cond).distinct()


class DocumentFilter(django_filters.FilterSet):
    """Multi-value (comma-separated) filtering for standard/doc_type/status:
    ?standard=ISO9001,ISO17025 → standard__in. category/area stay exact-match."""
    standard = django_filters.BaseInFilter(field_name="standard", lookup_expr="in")
    doc_type = django_filters.BaseInFilter(field_name="doc_type", lookup_expr="in")
    status = django_filters.BaseInFilter(field_name="status", lookup_expr="in")

    class Meta:
        model = Document
        fields = ["standard", "doc_type", "status", "category", "area"]


class DocumentViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filterset_class = DocumentFilter
    search_fields = ["doc_number", "title_en", "title_th"]
    ordering_fields = ["doc_number", "title_en", "updated_at", "status"]
    ordering = ["doc_number"]

    def get_queryset(self):
        # the catalog is browsable by everyone; content/edit/download stay ACL-gated
        qs = catalog_documents(self.request.user)
        # Category subtree filter by materialized path. Use an explicit boundary
        # (exact node OR descendants under "<path>/") so sibling codes that share a
        # prefix (e.g. SOP/COM vs SOP/COMP) don't bleed into each other.
        path = self.request.query_params.get("category_path")
        if path:
            qs = qs.filter(Q(category__path=path) | Q(category__path__startswith=f"{path}/"))
        return qs

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.action == "list":
            ctx["readable_ids"] = readable_document_ids(self.request.user)
        return ctx

    def get_serializer_class(self):
        return DocumentDetailSerializer if self.action == "retrieve" else DocumentListSerializer

    @action(detail=False, methods=["get"], url_path="export-pdf")
    def export_pdf(self, request):
        """PDF export of the (filtered) document library — same columns as the table."""
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, Spacer
        from . import pdf

        qs = self.filter_queryset(self.get_queryset()).order_by("doc_number")
        applied = [
            ("Std", (request.query_params.get("standard") or "").replace(",", ", ")),
            ("Type", (request.query_params.get("doc_type") or "").replace(",", ", ")),
            ("Status", (request.query_params.get("status") or "").replace(",", ", ")),
            ("Category", request.query_params.get("category_path") or ""),
        ]
        rows = [[
            d.doc_number, d.title_en, d.standard, d.doc_type, d.rev,
            d.get_status_display(), d.clause or "—",
            ", ".join(t.name for t in d.tags.all()) or "—",
        ] for d in qs.prefetch_related("tags")]

        def build(elements, st):
            pdf.letterhead(elements, st)
            elements.append(Paragraph("Document Library", st["ReportTitle"]))
            pdf.filter_caption(elements, st, applied)
            elements.append(Paragraph(f"{len(rows)} document(s)", st["Normal"]))
            elements.append(Spacer(1, 6))
            elements.append(pdf.data_table(
                ["Doc No.", "Title", "Std", "Type", "Rev", "Status", "Clause", "Tags"],
                rows or [["—"] * 8], st,
                col_widths=[26 * mm, 46 * mm, 20 * mm, 14 * mm, 12 * mm, 22 * mm, 16 * mm, 24 * mm],
                nowrap_cols={0, 2, 3},
            ))

        return pdf.render_pdf("document_library.pdf", build, request.user)

    # ── create (metadata only; file is uploaded later via check-in) ───────
    def create(self, request, *args, **kwargs):
        user = request.user
        if not user.has_perm_code("doc.create"):
            return Response({"detail": "No create permission."}, status=403)
        data = request.data
        standard = data.get("standard")
        doc_type = data.get("doc_type")
        area = (data.get("area") or "").upper()
        if not standard or not doc_type:
            return Response({"detail": "standard and doc_type are required."}, status=400)
        category = _ensure_category(standard, doc_type, area)
        doc_number, seq = _next_doc_number(standard, doc_type, area)
        doc = Document.objects.create(
            doc_number=doc_number, standard=standard, doc_type=doc_type, area=area, seq=seq,
            title_en=data.get("title_en", ""), title_th=data.get("title_th", ""),
            description=data.get("description", ""), clause=data.get("clause", ""),
            category=category, owner=user, status="draft",
        )
        # references: list of document ids in the same family
        ref_ids = data.get("references") or []
        if isinstance(ref_ids, str):
            ref_ids = [r for r in ref_ids.split(",") if r]
        if ref_ids:
            doc.references.set(Document.objects.filter(id__in=ref_ids, standard=standard))
        # tags (comma-separated or list)
        tags = data.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        for name in tags:
            tag, _ = Tag.objects.get_or_create(name=name)
            doc.tags.add(tag)
        services.record(user, "create", doc, {"doc_number": doc_number}, request)
        return Response(DocumentDetailSerializer(doc, context={"request": request}).data,
                        status=status.HTTP_201_CREATED)

    # ── edit metadata (draft/rejected only) ───────────────────────────────
    def update(self, request, *args, **kwargs):
        return self._update_metadata(request, partial=kwargs.get("partial", False))

    def partial_update(self, request, *args, **kwargs):
        return self._update_metadata(request, partial=True)

    def _update_metadata(self, request, partial):
        doc = self.get_object()
        if not services.can(request.user, doc, "edit"):
            return Response({"detail": "No edit permission."}, status=403)
        # Draft/rejected are freely editable. A published document may also be edited
        # while it is checked out by this user — that is an in-progress revision, and the
        # header changes (clause/references/etc.) are frozen into the docx on next publish.
        checked_out_by_me = doc.checked_out_by_id == request.user.id
        if doc.status not in ("draft", "rejected") and not checked_out_by_me:
            return Response(
                {"detail": "Only draft/rejected documents, or a published document you "
                           "have checked out, can be edited."},
                status=409,
            )
        data = request.data
        for field in ("title_en", "title_th", "description", "clause"):
            if field in data:
                setattr(doc, field, data.get(field) or "")
        doc.save()
        if "references" in data:
            ref_ids = data.get("references") or []
            if isinstance(ref_ids, str):
                ref_ids = [r for r in ref_ids.split(",") if r]
            doc.references.set(Document.objects.filter(id__in=ref_ids, standard=doc.standard))
        if "tags" in data:
            tags = data.get("tags") or []
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",") if t.strip()]
            doc.tags.clear()
            for name in tags:
                tag, _ = Tag.objects.get_or_create(name=name)
                doc.tags.add(tag)
        services.record(request.user, "update", doc, {"fields": "metadata"}, request)
        return Response(DocumentDetailSerializer(doc, context={"request": request}).data)

    @action(detail=True, methods=["get"], url_path="template")
    def template(self, request, pk=None):
        """Download a blank authoring .docx template (3 deletable starters per section)."""
        from django.http import HttpResponse
        doc = self.get_object()
        if not services.can(request.user, doc, "read"):
            return Response({"detail": "No read permission. Request access first."}, status=403)
        content = embed_thumbnail(build_docx(doc, filled=False))
        resp = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        resp["Content-Disposition"] = f'attachment; filename="{doc.doc_number}_template.docx"'
        return resp

    @action(detail=True, methods=["get"], url_path="preview")
    def preview(self, request, pk=None):
        """Read-gated .docx of the actual document (content filled) — used by the in-app
        docx preview so the viewer shows full content, not the blanked template."""
        from django.http import HttpResponse
        doc = self.get_object()
        if not services.can(request.user, doc, "read"):
            return Response({"detail": "No read permission. Request access first."}, status=403)
        content = _controlled_docx_bytes(doc, filled=True)
        resp = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        resp["Content-Disposition"] = f'inline; filename="{doc.doc_number}_preview.docx"'
        return resp

    # ── lifecycle actions ────────────────────────────────────────────────
    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def checkin(self, request, pk=None):
        doc = self.get_object()
        if doc.checked_out_by_id != request.user.id:
            return Response({"detail": "You do not hold the checkout."}, status=403)
        file_obj = request.FILES.get("file")
        if not file_obj:
            return Response({"file": ["Required."]}, status=400)
        version = _save_version(doc, request.user, file_obj,
                                request.data.get("change_summary", ""), bump="minor")
        doc.current_version = version
        doc.checked_out_by = None
        doc.checked_out_at = None
        if doc.status == "published":
            doc.status = "draft"
        doc.save(update_fields=["current_version", "checked_out_by", "checked_out_at", "status"])
        services.record(request.user, "checkin", doc,
                        {"version": version.version_label}, request)
        return Response(DocumentDetailSerializer(doc, context={"request": request}).data)

    @action(detail=True, methods=["get"])
    def compare(self, request, pk=None):
        doc = self.get_object()
        v_from = doc.versions.filter(id=request.query_params.get("from")).first()
        v_to = doc.versions.filter(id=request.query_params.get("to")).first()
        if not v_from or not v_to:
            return Response({"detail": "from/to versions required."}, status=400)
        changed = [f for f in ["file_hash", "change_summary"]
                   if getattr(v_from, f) != getattr(v_to, f)]
        import difflib
        # prefer the dedicated plain-text field; fall back to the markdown body for
        # older versions (e.g. imported .md) that predate diff_text.
        from_text = v_from.diff_text or v_from.content_text or ""
        to_text = v_to.diff_text or v_to.content_text or ""
        diff = list(difflib.unified_diff(
            from_text.splitlines(),
            to_text.splitlines(),
            fromfile=f"v{v_from.version_label}", tofile=f"v{v_to.version_label}", lineterm="",
        ))
        return Response({
            "from": DocumentVersionSerializer(v_from).data,
            "to": DocumentVersionSerializer(v_to).data,
            "changed_fields": changed,
            "diff": "\n".join(diff) or "(no textual difference)",
        })

    @action(detail=True, methods=["get"], url_path="ack-status")
    def ack_status(self, request, pk=None):
        doc = self.get_object()
        if not doc.current_version:
            return Response({"acknowledged": [], "count": 0})
        acks = doc.current_version.acknowledgements.select_related("user")
        done = [a for a in acks if a.acknowledged_at]
        pending = [a for a in acks if not a.acknowledged_at]
        total = acks.count()
        return Response({
            "version": doc.current_version.version_label,
            "total": total,
            "done": len(done),
            "pending": len(pending),
            "completion_pct": round(100 * len(done) / total) if total else 0,
            "acknowledged": [{"user": a.user.username, "at": a.acknowledged_at} for a in done],
            "outstanding": [{"user": a.user.username} for a in pending],
        })

    # ── lifecycle actions (existing) ──────────────────────────────────────
    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        doc = self.get_object()
        if not services.can(request.user, doc, "edit"):
            return Response({"detail": "No edit permission."}, status=403)
        if doc.status not in ("draft", "rejected"):
            return Response({"detail": "Only draft/rejected can be submitted."}, status=409)
        chain = request.data.get("chain") or []
        has_review = any(s.get("type") == "review" for s in chain)
        has_approve = any(s.get("type") == "approve" for s in chain)
        if not (has_review and has_approve):
            return Response(
                {"detail": "At least one reviewer and one approver are required."}, status=400
            )
        # ISO: the author must not review or approve their own document (no self-approval)
        if any(str(s.get("approver_id")) == str(doc.owner_id) for s in chain):
            return Response(
                {"detail": "The author cannot be a reviewer or approver of their own document."},
                status=400,
            )
        services.submit_for_review(doc, request.user, chain, request)
        return Response(DocumentDetailSerializer(doc, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def checkout(self, request, pk=None):
        doc = self.get_object()
        if not services.can(request.user, doc, "edit"):
            return Response({"detail": "No edit permission."}, status=403)
        from datetime import timedelta

        from django.utils import timezone
        # A stale lock (held by someone else beyond the auto-expiry window) is released
        # automatically so a forgotten checkout never blocks the document permanently.
        if doc.checked_out_by and doc.checked_out_by_id != request.user.id:
            expired = (
                doc.checked_out_at is not None
                and timezone.now() - doc.checked_out_at
                > timedelta(hours=CHECKOUT_EXPIRY_HOURS)
            )
            if not expired:
                holder = doc.checked_out_by.get_full_name() or doc.checked_out_by.username
                since = (timezone.localtime(doc.checked_out_at).strftime("%Y-%m-%d %H:%M")
                         if doc.checked_out_at else "?")
                return Response(
                    {"detail": f"Already checked out by {holder} since {since}. "
                               f"It auto-releases after {CHECKOUT_EXPIRY_HOURS}h, or a "
                               f"controller can force-unlock it."},
                    status=409,
                )
            services.record(request.user, "checkout_expired", doc,
                            {"released_from": doc.checked_out_by.username}, request)
        doc.checked_out_by = request.user
        doc.checked_out_at = timezone.now()
        doc.save(update_fields=["checked_out_by", "checked_out_at"])
        services.record(request.user, "checkout", doc, request=request)
        return Response({"detail": "Checked out."})

    @action(detail=True, methods=["post"], url_path="cancel-checkout")
    def cancel_checkout(self, request, pk=None):
        """Release a checkout WITHOUT uploading a new version. The holder can always
        cancel their own; a controller (manage) can force-release anyone's lock."""
        doc = self.get_object()
        if not doc.checked_out_by:
            return Response({"detail": "Document is not checked out."}, status=409)
        is_holder = doc.checked_out_by_id == request.user.id
        is_controller = services.can(request.user, doc, "manage")
        if not (is_holder or is_controller):
            return Response(
                {"detail": "Only the checkout holder or a controller can release this lock."},
                status=403,
            )
        released_from = doc.checked_out_by.username
        doc.checked_out_by = None
        doc.checked_out_at = None
        doc.save(update_fields=["checked_out_by", "checked_out_at"])
        services.record(request.user,
                        "checkout_cancel" if is_holder else "checkout_force_unlock",
                        doc, {"released_from": released_from}, request)
        return Response(DocumentDetailSerializer(doc, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def obsolete(self, request, pk=None):
        doc = self.get_object()
        if not services.can(request.user, doc, "manage"):
            return Response({"detail": "No manage permission."}, status=403)
        if doc.status != "published":
            return Response({"detail": "Only published can be obsoleted."}, status=409)
        services.obsolete_document(doc, request.user, request)
        return Response(DocumentDetailSerializer(doc, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def acknowledge(self, request, pk=None):
        doc = self.get_object()
        if not doc.current_version:
            return Response({"detail": "No current version."}, status=409)
        ReadAcknowledgement.objects.update_or_create(
            version=doc.current_version, user=request.user,
            defaults={"acknowledged_at": timezone.now()},
        )
        services.record(request.user, "acknowledge", doc,
                        {"version": doc.current_version.version_label}, request)
        return Response({"detail": "Acknowledged."})

    @action(detail=True, methods=["get", "post"])
    def distribution(self, request, pk=None):
        doc = self.get_object()
        if request.method == "GET":
            return Response({
                "users": [{"id": u.id, "username": u.username} for u in doc.distribution.all()],
                "rows": [
                    {"id": r.id, "copy_no": r.copy_no, "holder": r.holder,
                     "location": r.location, "order": r.order}
                    for r in doc.distribution_rows.all()
                ],
            })
        if not services.can(request.user, doc, "manage"):
            return Response({"detail": "No manage permission."}, status=403)
        # acknowledgement recipients (M2M of users)
        if "users" in request.data:
            user_ids = request.data.get("users", [])
            doc.distribution.set(user_ids)
            if doc.status == "published" and doc.current_version:
                for uid in user_ids:
                    ReadAcknowledgement.objects.get_or_create(
                        version=doc.current_version, user_id=uid,
                        defaults={"acknowledged_at": None},
                    )
        # printed controlled-copy rows (copy no. / holder / location)
        if "rows" in request.data:
            from .models import DocumentDistribution
            doc.distribution_rows.all().delete()
            for i, row in enumerate(request.data.get("rows", [])):
                DocumentDistribution.objects.create(
                    document=doc, order=i,
                    copy_no=(row.get("copy_no") or "")[:20],
                    holder=(row.get("holder") or "")[:200],
                    location=(row.get("location") or "")[:200],
                )
        services.record(request.user, "acl_change", doc, {"distribution": "updated"}, request)
        return Response({"detail": "Distribution updated."})

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        """Download the controlled document. Users with edit rights get the .docx;
        read/download-only users get a PDF stamped with their name + timestamp."""
        from django.http import HttpResponse
        doc = self.get_object()
        if not services.can(request.user, doc, "download"):
            return Response({"detail": "No download permission."}, status=403)
        version_label = doc.current_version.version_label if doc.current_version else None
        can_edit = services.can(request.user, doc, "edit")
        if can_edit:
            content = _controlled_docx_bytes(doc, filled=True)
            # only the generated (markdown-rendered) docx carries an embeddable thumbnail
            if not _version_is_uploaded_docx(doc.current_version):
                content = embed_thumbnail(content)
            services.record(request.user, "download", doc,
                            {"version": version_label, "format": "docx"}, request)
            resp = HttpResponse(
                content,
                content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
            resp["Content-Disposition"] = f'attachment; filename="{doc.doc_number}.docx"'
            return resp
        # read/download only → stamped PDF (controlled-copy traceability)
        stamp = f"Printed by {request.user.username} · {timezone.localtime():%Y-%m-%d %H:%M}"
        from doc_templates.docx_builder import WATERMARK
        try:
            pdf = to_pdf(_controlled_docx_bytes(doc, filled=True, stamp=stamp),
                         watermark=WATERMARK.get(doc.status, ""))
        except Exception:
            return Response({"detail": "PDF conversion unavailable on the server."}, status=503)
        services.record(request.user, "download", doc,
                        {"version": version_label, "format": "pdf"}, request)
        resp = HttpResponse(pdf, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{doc.doc_number}.pdf"'
        return resp

    @action(detail=True, methods=["get"], url_path="download-pdf")
    def download_pdf(self, request, pk=None):
        """Download a stamped PDF copy. Available to anyone with READ access.

        Optional ?version=<id> renders that specific version:
          * current version → watermark follows the document status
            (published → CONTROLLED COPY, i.e. the cover-page look);
          * older/non-current version → watermarked SUPERSEDED.
        """
        from django.http import HttpResponse
        from doc_templates import build_docx
        doc = self.get_object()
        if not services.can(request.user, doc, "read"):
            return Response({"detail": "No read permission."}, status=403)

        version_id = request.query_params.get("version")
        version = doc.versions.filter(id=version_id).first() if version_id else doc.current_version
        if version is None:
            return Response({"detail": "Version not found."}, status=404)
        is_current = doc.current_version_id == version.id
        from doc_templates.docx_builder import WATERMARK
        watermark = WATERMARK.get(doc.status, "") if is_current else "SUPERSEDED"
        stamp = f"Printed by {request.user.username} · {timezone.localtime():%Y-%m-%d %H:%M}"

        try:
            if is_current:
                # current version: use the controlled bytes (uploaded docx served verbatim,
                # rev0 markdown rendered) so the published copy matches the cover-page view.
                # Field-based TOC is fine — to_pdf() refreshes it (real page numbers) via UNO.
                docx_bytes = _controlled_docx_bytes(doc, filled=True, stamp=stamp)
            else:
                # historical version: render that version's markdown with a SUPERSEDED mark
                docx_bytes = build_docx(doc, filled=True, stamp=stamp,
                                        version=version, watermark=watermark)
            pdf = to_pdf(docx_bytes, watermark=watermark)
        except Exception:
            return Response({"detail": "PDF conversion unavailable on the server."}, status=503)

        services.record(request.user, "download", doc,
                        {"version": version.version_label, "format": "pdf"}, request)
        resp = HttpResponse(pdf, content_type="application/pdf")
        suffix = "" if is_current else f"_v{version.version_label}"
        resp["Content-Disposition"] = f'attachment; filename="{doc.doc_number}{suffix}.pdf"'
        return resp

    @action(detail=True, methods=["get"], url_path="download-source")
    def download_source(self, request, pk=None):
        """Download the original uploaded source file (e.g. .md) if one exists."""
        doc = self.get_object()
        if not services.can(request.user, doc, "download"):
            return Response({"detail": "No download permission."}, status=403)
        version_id = request.query_params.get("version")
        version = (
            doc.versions.filter(id=version_id).first() if version_id else doc.current_version
        )
        if not version or not version.file:
            return Response({"detail": "No source file available."}, status=404)
        services.record(request.user, "download", doc,
                        {"version": version.version_label, "source": True}, request)
        return FileResponse(version.file.open("rb"),
                            as_attachment=True, filename=version.file_name or "document")

    @action(detail=True, methods=["get"])
    def audit(self, request, pk=None):
        doc = self.get_object()
        logs = AuditLog.objects.filter(entity_type="Document", entity_id=doc.id)
        return Response(AuditLogSerializer(logs, many=True).data)

    @action(detail=True, methods=["get"])
    def versions(self, request, pk=None):
        doc = self.get_object()
        return Response(DocumentVersionSerializer(doc.versions.all(), many=True).data)


class ApprovalStepViewSet(viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    queryset = ApprovalStep.objects.select_related("document", "version", "approver")
    serializer_class = ApprovalStepSerializer

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        step = self.get_object()
        if step.approver_id != request.user.id:
            return Response({"detail": "Not your step."}, status=403)
        decision = request.data.get("recommendation", "approve")
        services.apply_review(step, decision, request.data.get("comment", ""), request.user, request)
        return Response(ApprovalStepSerializer(step).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        step = self.get_object()
        if step.approver_id != request.user.id:
            return Response({"detail": "Not your step."}, status=403)
        eff = request.data.get("effective_date") or None
        if eff:
            from datetime import date
            try:
                eff_date = date.fromisoformat(str(eff)[:10])
            except ValueError:
                return Response({"effective_date": ["Invalid date."]}, status=400)
            if eff_date <= timezone.now().date():
                return Response(
                    {"effective_date": ["Effective date must be in the future."]}, status=400
                )
        services.apply_approval(step, request.data.get("comment", ""), eff, request.user, request)
        return Response(ApprovalStepSerializer(step).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        step = self.get_object()
        if step.approver_id != request.user.id:
            return Response({"detail": "Not your step."}, status=403)
        comment = request.data.get("comment", "")
        if not comment:
            return Response({"comment": ["Required when rejecting."]}, status=400)
        services.apply_rejection(step, comment, request.user, request)
        return Response(ApprovalStepSerializer(step).data)


class CategoryViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    filterset_fields = ["standard", "parent"]
    pagination_class = None

    def _check_manage(self, request):
        u = request.user
        return u.is_superuser or {"Administrator", "DocumentController"} & set(u.role_names())

    def perform_create(self, serializer):
        parent = serializer.validated_data.get("parent")
        standard = serializer.validated_data.get("standard") or (parent.standard if parent else None)
        code = serializer.validated_data.get("code", "")
        base = parent.path if parent else standard
        serializer.save(standard=standard, path=f"{base}/{code}" if base else code)

    def create(self, request, *args, **kwargs):
        if not self._check_manage(request):
            return Response({"detail": "Only controllers can manage categories."}, status=403)
        data = request.data
        # Preferred path: ISO family + document type + area (mirrors New Document); the
        # Standard -> DocType -> Area tree (incl. intermediate nodes) is created automatically.
        if data.get("doc_type"):
            standard = data.get("standard")
            if not standard:
                return Response({"standard": ["Required."]}, status=400)
            leaf = _ensure_category(standard, data["doc_type"], (data.get("area") or "").upper())
            updates = []
            if data.get("name"):
                leaf.name = data["name"]; updates.append("name")
            if data.get("review_cycle_months"):
                leaf.review_cycle_months = data["review_cycle_months"]; updates.append("review_cycle_months")
            if data.get("retain_years_after_obsolete"):
                leaf.retain_years_after_obsolete = data["retain_years_after_obsolete"]
                updates.append("retain_years_after_obsolete")
            if updates:
                leaf.save(update_fields=updates)
            return Response(CategorySerializer(leaf).data, status=201)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if not self._check_manage(request):
            return Response({"detail": "Only controllers can manage categories."}, status=403)
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        category = serializer.save()
        # recompute this node's path and all descendants (parent/code may have changed)
        self._recompute_paths(category)

    def _recompute_paths(self, category):
        parent = category.parent
        base = parent.path if parent else category.standard
        category.path = f"{base}/{category.code}" if base else category.code
        category.standard = parent.standard if parent else category.standard
        category.save(update_fields=["path", "standard"])
        for child in category.children.all():
            self._recompute_paths(child)

    def destroy(self, request, *args, **kwargs):
        if not self._check_manage(request):
            return Response({"detail": "Only controllers can manage categories."}, status=403)
        category = self.get_object()
        if category.documents.exists():
            return Response({"detail": "Category has documents; cannot delete."}, status=409)
        if category.children.exists():
            return Response({"detail": "Category has sub-categories; delete those first."}, status=409)
        return super().destroy(request, *args, **kwargs)


class AccessControlViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    queryset = AccessControlEntry.objects.select_related("category", "role", "user").all()
    serializer_class = AccessControlEntrySerializer
    filterset_fields = ["document", "category"]
    pagination_class = None

    def perform_create(self, serializer):
        entry = serializer.save()
        services.record(self.request.user, "acl_change", entry.document or entry.category,
                        {"permission": entry.permission}, self.request)


class ClauseViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    queryset = Clause.objects.all()
    serializer_class = ClauseSerializer
    filterset_fields = ["standard"]
    pagination_class = None

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        # sort by standard then numeric clause version (so 10 comes after 4)
        def keyfn(c):
            return (c.standard, [int(n) for n in re.findall(r"\d+", c.code)])
        data = ClauseSerializer(sorted(qs, key=keyfn), many=True).data
        return Response(data)

    def _check_manage(self, request):
        u = request.user
        return u.is_superuser or {"Administrator", "DocumentController"} & set(u.role_names())

    def create(self, request, *args, **kwargs):
        if not self._check_manage(request):
            return Response({"detail": "Only controllers can manage clauses."}, status=403)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if not self._check_manage(request):
            return Response({"detail": "Only controllers can manage clauses."}, status=403)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not self._check_manage(request):
            return Response({"detail": "Only controllers can manage clauses."}, status=403)
        return super().destroy(request, *args, **kwargs)


class DocumentVersionViewSet(viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    queryset = DocumentVersion.objects.select_related("document")
    serializer_class = DocumentVersionSerializer

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        version = self.get_object()
        doc = version.document
        if not services.can(request.user, doc, "edit"):
            return Response({"detail": "No edit permission."}, status=403)
        cur = doc.current_version
        major = cur.major if cur else 0
        minor = (cur.minor if cur else 0) + 1
        new_version = DocumentVersion.objects.create(
            document=doc, version_label=f"{major}.{minor}", major=major, minor=minor,
            rev=doc.rev, file_name=version.file_name, file_type=version.file_type,
            file_size=version.file_size, file_hash=version.file_hash,
            content_text=version.content_text, diff_text=version.diff_text,
            change_summary=f"Restored from v{version.version_label}",
            author=request.user,
        )
        if version.file:
            new_version.file.save(version.file_name, version.file.open("rb"), save=True)
        doc.current_version = new_version
        doc.status = "draft"
        doc.save(update_fields=["current_version", "status"])
        services.record(request.user, "new_version", doc,
                        {"restored_from": version.version_label}, request)
        return Response(DocumentVersionSerializer(new_version).data)


class SavedSearchViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = SavedSearchSerializer
    pagination_class = None

    def get_queryset(self):
        return SavedSearch.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class AccessRequestViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = AccessRequestSerializer
    pagination_class = None

    def get_queryset(self):
        user = self.request.user
        qs = AccessRequest.objects.select_related("document", "user")
        # controllers/admins see all pending; others see their own
        if user.is_superuser or {"Administrator", "DocumentController"} & set(user.role_names()):
            return qs
        return qs.filter(user=user)

    def perform_create(self, serializer):
        req = serializer.save(user=self.request.user)
        services.record(self.request.user, "acl_change", req.document,
                        {"access_request": req.permission}, self.request)
        controllers = User.objects.filter(
            roles__name__in=["Administrator", "DocumentController"], is_active=True
        ).distinct()
        services.notify(
            "access_requested",
            f"[DMS] Access requested: {req.document.doc_number}",
            f"{self.request.user.username} requested '{req.permission}' access to "
            f"{req.document.doc_number} — {req.document.title_en}.\n\n{req.reason or ''}",
            list(controllers),
        )

    def _decide(self, request, pk, approve):
        req = self.get_object()
        user = request.user
        if not (user.is_superuser or {"Administrator", "DocumentController"} & set(user.role_names())):
            return Response({"detail": "Only controllers can decide."}, status=403)
        req.status = "approved" if approve else "denied"
        req.decided_by = user
        req.decided_at = timezone.now()
        req.save(update_fields=["status", "decided_by", "decided_at"])
        if approve:
            AccessControlEntry.objects.get_or_create(
                document=req.document, user=req.user, permission=req.permission
            )
        services.record(user, "acl_change", req.document,
                        {"access_request": req.status}, request)
        services.notify(
            "access_decided",
            f"[DMS] Access request {req.status}: {req.document.doc_number}",
            f"Your request for '{req.permission}' access to {req.document.doc_number} "
            f"— {req.document.title_en} was {req.status}.",
            [req.user],
        )
        return Response(AccessRequestSerializer(req).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._decide(request, pk, True)

    @action(detail=True, methods=["post"])
    def deny(self, request, pk=None):
        return self._decide(request, pk, False)


@api_view(["GET"])
@perm_classes([IsAuthenticated])
def tags_list(request):
    return Response(list(Tag.objects.values("id", "name")))


import django_filters
from rest_framework import generics


class AuditLogFilter(django_filters.FilterSet):
    actor = django_filters.CharFilter(field_name="actor__username", lookup_expr="icontains")
    action = django_filters.CharFilter(field_name="action")
    entity_type = django_filters.CharFilter(field_name="entity_type", lookup_expr="iexact")
    after = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")
    before = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="lte")
    duration = django_filters.ChoiceFilter(
        method="filter_duration",
        choices=[("1day", "Last 1 day"), ("7day", "Last 7 days"), ("1month", "Last 1 month")],
    )

    DURATIONS = {"1day": 1, "7day": 7, "1month": 30}

    def filter_duration(self, queryset, name, value):
        days = self.DURATIONS.get(value)
        if not days:
            return queryset
        return queryset.filter(created_at__gte=timezone.now() - timedelta(days=days))

    class Meta:
        model = AuditLog
        fields = ["action", "entity_type", "actor", "after", "before", "duration"]


class GlobalAuditView(generics.ListAPIView):
    """Paginated + filterable global audit log (Admin only)."""
    permission_classes = [IsAdminUser]
    serializer_class = AuditLogSerializer
    queryset = AuditLog.objects.select_related("actor").all()
    filterset_class = AuditLogFilter
    search_fields = ["action", "entity_type", "actor__username"]
    ordering_fields = ["created_at", "action"]
    ordering = ["-created_at"]


@api_view(["GET"])
@perm_classes([IsAdminUser])
def audit_export(request):
    """Export the (filtered) audit log as PDF. Honours the same query params as the list."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer
    from . import pdf

    qs = AuditLog.objects.select_related("actor").all().order_by("-created_at")
    qs = AuditLogFilter(request.query_params, queryset=qs).qs

    applied = [
        ("Action", request.query_params.get("action") or ""),
        ("Entity", request.query_params.get("entity_type") or ""),
        ("Actor", request.query_params.get("actor") or ""),
        ("Duration", request.query_params.get("duration") or ""),
    ]
    rows = [[
        log.created_at.strftime("%Y-%m-%d %H:%M"),
        log.actor.username if log.actor else "system",
        log.action, log.entity_type, str(log.entity_id or ""), log.ip_address or "",
    ] for log in qs.iterator()]

    def build(elements, st):
        pdf.letterhead(elements, st)
        elements.append(Paragraph("Audit Log", st["ReportTitle"]))
        pdf.filter_caption(elements, st, applied)
        elements.append(Paragraph(f"{len(rows)} entr(ies)", st["Normal"]))
        elements.append(Spacer(1, 6))
        elements.append(pdf.data_table(
            ["Timestamp", "Actor", "Action", "Entity", "Entity ID", "IP"],
            rows or [["—"] * 6], st,
            col_widths=[30 * mm, 28 * mm, 26 * mm, 34 * mm, 36 * mm, 24 * mm],
            nowrap_cols={0},
        ))

    return pdf.render_pdf("audit_log.pdf", build, request.user)


@api_view(["POST"])
@perm_classes([IsAdminUser])
def reset_demo(request):
    """Admin: reset all document data to the freshly-imported baseline (for testing)."""
    result = services.reset_to_initial()
    return Response({"detail": "Reset to initial state.", **result})


@api_view(["POST"])
@perm_classes([IsAdminUser])
def seed_demo(request):
    """Admin: generate demo documents stuck in each workflow step (cleared by reset).
    Optional body {"standards": ["ISO9001", ...]} limits which families to generate."""
    standards = request.data.get("standards") or None
    result = services.seed_demo_data(extra_user=request.user, standards=standards)
    return Response({"detail": "Demo data generated.", **result})


@api_view(["GET"])
@perm_classes([IsAuthenticated])
def review_queue(request):
    steps = ApprovalStep.objects.filter(
        approver=request.user, type="review", decision="pending",
        document__status="in_review",
    ).select_related("document", "version")
    return Response(_queue_payload(steps))


@api_view(["GET"])
@perm_classes([IsAuthenticated])
def approval_queue(request):
    steps = ApprovalStep.objects.filter(
        approver=request.user, type="approve", decision="pending",
        document__status="pending_approval",
    ).select_related("document", "version")
    # Approvers act sequentially: only surface a step once every approve step with a lower
    # step_order on the same document has been approved (so each approver sees it in turn).
    ready = [
        s for s in steps
        if not ApprovalStep.objects.filter(
            document=s.document, type="approve", step_order__lt=s.step_order
        ).exclude(decision="approved").exists()
    ]
    return Response(_queue_payload(ready))


def _queue_payload(steps):
    return [
        {
            "step_id": s.id, "step_order": s.step_order, "type": s.type,
            "version_label": s.version.version_label,
            "document": {"id": s.document.id, "doc_number": s.document.doc_number,
                         "title_en": s.document.title_en,
                         "standard": s.document.standard},
        }
        for s in steps
    ]


@api_view(["GET"])
@perm_classes([IsAuthenticated])
def search(request):
    qs = catalog_documents(request.user)
    q = request.query_params.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(doc_number__icontains=q) | Q(title_en__icontains=q)
            | Q(title_th__icontains=q) | Q(description__icontains=q)
            | Q(tags__name__icontains=q) | Q(versions__content_text__icontains=q)
            | Q(versions__diff_text__icontains=q)
        ).distinct()
    for field in ["standard", "doc_type", "status", "area"]:
        val = request.query_params.get(field)
        if val:
            qs = qs.filter(**{field: val})
    if request.query_params.get("status") is None:
        qs = qs.exclude(status="archived")
    data = DocumentListSerializer(
        qs[:200], many=True,
        context={"request": request, "readable_ids": readable_document_ids(request.user)},
    ).data

    def facet(field):
        counts = {}
        for row in qs.values(field):
            counts[row[field]] = counts.get(row[field], 0) + 1
        return [{"value": k, "count": v} for k, v in sorted(counts.items()) if k]

    return Response({
        "count": qs.count(),
        "results": data,
        "facets": {
            "standard": facet("standard"),
            "doc_type": facet("doc_type"),
            "status": facet("status"),
            "area": facet("area"),
        },
    })


@api_view(["GET"])
@perm_classes([IsAuthenticated])
def dashboard(request):
    from datetime import timedelta

    user = request.user
    visible = acl_visible_documents(user)

    # optional ISO-family filter (comma-separated list of standards)
    fams = [s for s in (request.query_params.get("standard") or "").split(",") if s]
    if fams:
        visible = visible.filter(standard__in=fams)

    def fam_counts(qs):
        """{standard: count} for a document queryset (clears ordering for distinct group)."""
        out = {}
        for row in qs.order_by().values("standard"):
            out[row["standard"]] = out.get(row["standard"], 0) + 1
        return out

    by_status = {}
    by_status_family = {}  # status -> {standard: count}
    for row in visible.values("status", "standard"):
        s, std = row["status"], row["standard"]
        by_status[s] = by_status.get(s, 0) + 1
        by_status_family.setdefault(s, {})
        by_status_family[s][std] = by_status_family[s].get(std, 0) + 1

    horizon = timezone.now().date() + timedelta(days=60)
    review_due_soon_qs = visible.filter(
        status="published", review_due_date__isnull=False, review_due_date__lte=horizon
    )
    drafts_qs = visible.filter(owner=user, status__in=["draft", "rejected"])
    acks_qs = ReadAcknowledgement.objects.filter(
        user=user, acknowledged_at__isnull=True, version__document__status="published"
    )
    review_steps = ApprovalStep.objects.filter(
        approver=user, type="review", decision="pending", document__status="in_review")
    approval_steps = ApprovalStep.objects.filter(
        approver=user, type="approve", decision="pending", document__status="pending_approval")
    if fams:
        review_steps = review_steps.filter(document__standard__in=fams)
        approval_steps = approval_steps.filter(document__standard__in=fams)
        acks_qs = acks_qs.filter(version__document__standard__in=fams)

    def step_fam_counts(steps):
        out = {}
        for std in steps.values_list("document__standard", flat=True):
            out[std] = out.get(std, 0) + 1
        return out

    def ack_fam_counts(qs):
        out = {}
        for std in qs.values_list("version__document__standard", flat=True):
            out[std] = out.get(std, 0) + 1
        return out

    recent_qs = AuditLog.objects.select_related("actor").all()
    if fams:
        # limit to activity on documents/versions in the selected families
        fam_doc_ids = set(str(i) for i in visible.values_list("id", flat=True))
        fam_ver_ids = set(str(i) for i in DocumentVersion.objects.filter(
            document__standard__in=fams).values_list("id", flat=True))
        allowed = fam_doc_ids | fam_ver_ids
        recent = [a for a in recent_qs[:200] if str(a.entity_id) in allowed][:10]
    else:
        recent = recent_qs[:10]
    recent_data = AuditLogSerializer(recent, many=True).data
    # enrich activity rows with the related document's family + status (when applicable)
    doc_ids = [r["entity_id"] for r in recent_data
               if r["entity_type"] in ("Document", "DocumentVersion") and r["entity_id"]]
    doc_meta = {}
    if doc_ids:
        # DocumentVersion entity_id is a version id; resolve both to a Document
        for d in Document.objects.filter(id__in=doc_ids).values("id", "standard", "status"):
            doc_meta[str(d["id"])] = {"standard": d["standard"], "doc_status": d["status"]}
        for v in DocumentVersion.objects.filter(id__in=doc_ids).values(
                "id", "document__standard", "document__status"):
            doc_meta[str(v["id"])] = {"standard": v["document__standard"],
                                      "doc_status": v["document__status"]}
    for r in recent_data:
        meta = doc_meta.get(str(r["entity_id"])) if r["entity_id"] else None
        r["standard"] = meta["standard"] if meta else None
        r["doc_status"] = meta["doc_status"] if meta else None

    return Response({
        "review_pending": review_steps.count(),
        "approval_pending": approval_steps.count(),
        "my_drafts": drafts_qs.count(),
        "review_due_soon": review_due_soon_qs.count(),
        "my_pending_acks": acks_qs.count(),
        "by_status": by_status,
        "by_status_family": by_status_family,
        "total": visible.count(),
        "by_family": {
            "total": fam_counts(visible),
            "review_pending": step_fam_counts(review_steps),
            "approval_pending": step_fam_counts(approval_steps),
            "my_drafts": fam_counts(drafts_qs),
            "review_due_soon": fam_counts(review_due_soon_qs),
            "my_pending_acks": ack_fam_counts(acks_qs),
        },
        "recent_activity": recent_data,
    })


class ActionPlanItemFilter(django_filters.FilterSet):
    """Multi-value (comma-separated) filtering: ?standard=ISO9001,ISO17025 → standard__in."""
    standard = django_filters.BaseInFilter(field_name="standard", lookup_expr="in")
    category = django_filters.BaseInFilter(field_name="category", lookup_expr="in")
    status = django_filters.BaseInFilter(field_name="status", lookup_expr="in")
    responsible = django_filters.BaseInFilter(field_name="responsible", lookup_expr="in")
    frequency = django_filters.BaseInFilter(field_name="frequency", lookup_expr="in")

    class Meta:
        model = ActionPlanItem
        fields = ["standard", "category", "status", "responsible", "frequency"]


class ActionPlanItemViewSet(viewsets.ModelViewSet):
    """CRUD for ISO action-plan items. Read for all authenticated users;
    create/update/delete gated to the action_plan.manage permission
    (Administrator, DocumentController, ActionPlanManager)."""
    permission_classes = [IsAuthenticated]
    serializer_class = ActionPlanItemSerializer
    queryset = ActionPlanItem.objects.select_related("assigned_to", "created_by")
    filterset_class = ActionPlanItemFilter
    search_fields = ["title", "clause_ref", "responsible"]
    ordering_fields = ["due_date", "category", "status", "title", "standard"]
    ordering = ["due_date"]

    def _can_manage(self, request):
        return request.user.has_perm_code("action_plan.manage")

    def create(self, request, *args, **kwargs):
        if not self._can_manage(request):
            return Response({"detail": "No permission."}, status=status.HTTP_403_FORBIDDEN)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if not self._can_manage(request):
            return Response({"detail": "No permission."}, status=status.HTTP_403_FORBIDDEN)
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        if not self._can_manage(request):
            return Response({"detail": "No permission."}, status=status.HTTP_403_FORBIDDEN)
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not self._can_manage(request):
            return Response({"detail": "No permission."}, status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=["get"])
    def facets(self, request):
        """Distinct responsible/frequency values present (for filter dropdowns).
        Honours the standard filter so options are scoped to the chosen families."""
        qs = self.filter_queryset(self.get_queryset())
        # order_by() clears Meta.ordering so .distinct() collapses on the single column
        resp = sorted({v for v in qs.order_by().values_list("responsible", flat=True) if v})
        freq = sorted({v for v in qs.order_by().values_list("frequency", flat=True) if v})
        return Response({"responsible": resp, "frequency": freq})

    @action(detail=False, methods=["get"], url_path="export-pdf")
    def export_pdf(self, request):
        """PDF export of the (filtered) action plan with letterhead + filter caption."""
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, Spacer
        from . import pdf

        qs = self.filter_queryset(self.get_queryset())
        applied = [
            ("ISO family", (request.query_params.get("standard") or "").replace(",", ", ")),
            ("Category", (request.query_params.get("category") or "").replace(",", ", ")),
            ("Status", (request.query_params.get("status") or "").replace(",", ", ")),
            ("Responsible", (request.query_params.get("responsible") or "").replace(",", ", ")),
            ("Frequency", (request.query_params.get("frequency") or "").replace(",", ", ")),
        ]
        cat_label = dict(ActionPlanItem.CATEGORIES)
        status_label = dict(ActionPlanItem.STATUSES)
        rows = [[
            i.standard, i.title, cat_label.get(i.category, i.category), i.clause_ref or "—",
            i.responsible or "—", i.frequency or "—",
            i.due_date.isoformat() if i.due_date else "—", status_label.get(i.status, i.status),
        ] for i in qs]

        def build(elements, st):
            pdf.letterhead(elements, st)
            elements.append(Paragraph("Action Plan", st["ReportTitle"]))
            pdf.filter_caption(elements, st, applied)
            elements.append(Paragraph(f"{len(rows)} item(s)", st["Normal"]))
            elements.append(Spacer(1, 6))
            elements.append(pdf.data_table(
                ["Family", "Title", "Category", "Clause", "Responsible", "Frequency", "Due", "Status"],
                rows or [["—"] * 8], st,
                col_widths=[20 * mm, 40 * mm, 24 * mm, 20 * mm, 24 * mm, 18 * mm, 20 * mm, 18 * mm],
                nowrap_cols={0, 6},
            ))

        return pdf.render_pdf("action_plan.pdf", build, request.user)


class ResponsiblePartyViewSet(viewsets.ModelViewSet):
    """Managed enum of responsible parties. Read for authenticated; write gated
    to the category.manage permission (Administrator / DocumentController)."""
    permission_classes = [IsAuthenticated]
    serializer_class = ResponsiblePartySerializer
    queryset = ResponsibleParty.objects.all()
    pagination_class = None
    ordering = ["name"]

    def _check_manage(self, request):
        return request.user.has_perm_code("category.manage")

    def create(self, request, *args, **kwargs):
        if not self._check_manage(request):
            return Response({"detail": "Only controllers can manage responsible parties."}, status=403)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if not self._check_manage(request):
            return Response({"detail": "Only controllers can manage responsible parties."}, status=403)
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        if not self._check_manage(request):
            return Response({"detail": "Only controllers can manage responsible parties."}, status=403)
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not self._check_manage(request):
            return Response({"detail": "Only controllers can manage responsible parties."}, status=403)
        return super().destroy(request, *args, **kwargs)


class ReportSettingView(APIView):
    """Admin-configurable PDF report letterhead (singleton)."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response(ReportSettingSerializer(ReportSetting.get_solo()).data)

    def put(self, request):
        obj = ReportSetting.get_solo()
        serializer = ReportSettingSerializer(obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class NotificationSettingListView(generics.ListAPIView):
    """Admin: list email-notification toggles."""
    permission_classes = [IsAdminUser]
    serializer_class = NotificationSettingSerializer
    queryset = NotificationSetting.objects.all()
    pagination_class = None


class NotificationSettingUpdateView(APIView):
    """Admin: toggle a single notification setting by key."""
    permission_classes = [IsAdminUser]

    def patch(self, request, key):
        obj, _ = NotificationSetting.objects.get_or_create(key=key, defaults={"label": key})
        enabled = request.data.get("enabled")
        if enabled is not None:
            obj.enabled = bool(enabled)
            obj.save(update_fields=["enabled", "updated_at"])
        return Response(NotificationSettingSerializer(obj).data)


@api_view(["GET"])
@perm_classes([IsAuthenticated])
def health(request):
    return Response({"status": "ok"})
