"""Business logic: audit logging, lifecycle transitions, ACL resolution."""
import hashlib
from datetime import timedelta

from django.conf import settings
from django.core.management import call_command
from django.utils import timezone

from .models import (
    AccessControlEntry,
    ApprovalStep,
    AuditLog,
    Document,
    DocumentVersion,
    ReadAcknowledgement,
)


def get_client_ip(request):
    if request is None:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    return xff.split(",")[0].strip() if xff else request.META.get("REMOTE_ADDR")


def record(actor, action, entity, detail=None, request=None):
    AuditLog.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        entity_type=entity.__class__.__name__,
        entity_id=getattr(entity, "pk", None),
        detail=detail or {},
        ip_address=get_client_ip(request),
    )


def notify(key, subject, message, recipients):
    """Send an email for an event, but only if the admin toggle `key` is enabled.

    `recipients` is an iterable of users (or emails); users without an email are
    skipped. Sends a branded HTML body with a plain-text fallback. Never raises —
    delivery uses the configured backend (console in dev).
    """
    from django.core.mail import send_mail

    from .email_templates import render_email
    from .models import NotificationSetting

    if not NotificationSetting.is_enabled(key):
        return
    emails = []
    for r in recipients:
        email = getattr(r, "email", r)
        if email:
            emails.append(email)
    if not emails:
        return
    lines = [ln for ln in message.split("\n") if ln.strip()]
    html = render_email(subject, lines)
    send_mail(subject, message, None, list(set(emails)), fail_silently=True, html_message=html)


# ── ACL resolution ────────────────────────────────────────────────────────
# Ordered lowest → highest; each level implies all levels below it.
PERM_ORDER = ["read", "download", "edit", "review", "approve", "manage"]
_PERM_INDEX = {p: i for i, p in enumerate(PERM_ORDER)}


def _expand_perms(raw_perms):
    """Given a set of explicit permissions, add all implied lower-level ones."""
    if not raw_perms:
        return raw_perms
    max_idx = max(_PERM_INDEX[p] for p in raw_perms if p in _PERM_INDEX)
    return {p for p in PERM_ORDER if _PERM_INDEX[p] <= max_idx}


def user_permissions_for(user, document):
    """Return the set of ACL permissions a user effectively has on a document."""
    if user.is_superuser or "Administrator" in user.role_names():
        return set(PERM_ORDER)
    role_ids = list(user.roles.values_list("id", flat=True))
    perms = set()
    # document-level entries
    q = AccessControlEntry.objects.filter(document=document)
    # category (and ancestors) entries
    cat = document.category
    cat_ids = []
    while cat is not None:
        cat_ids.append(cat.id)
        cat = cat.parent
    q_cat = AccessControlEntry.objects.filter(category_id__in=cat_ids)
    for entry in list(q) + list(q_cat):
        if entry.user_id == user.id or (entry.role_id and entry.role_id in role_ids):
            perms.add(entry.permission)
    # Owner always can read/download/edit their own doc
    if document.owner_id == user.id:
        perms.update({"read", "download", "edit"})
    # anyone in the approval chain can at least read/download the document under review
    steps = document.approval_steps.filter(approver=user)
    if steps.exists():
        perms.update({"read", "download"})
        if steps.filter(type="review").exists():
            perms.add("review")
        if steps.filter(type="approve").exists():
            perms.add("approve")
    return _expand_perms(perms)


def can(user, document, permission):
    return permission in user_permissions_for(user, document)


# ── Lifecycle ──────────────────────────────────────────────────────────────
def submit_for_review(document, user, chain, request=None):
    """chain = list of dicts: {order, type, approver_id}."""
    document.approval_steps.all().delete()
    version = document.current_version
    for step in chain:
        ApprovalStep.objects.create(
            document=document, version=version,
            step_order=step["order"], type=step["type"], approver_id=step["approver_id"],
        )
    document.status = "in_review"
    document.checked_out_by = None
    document.checked_out_at = None
    document.save(update_fields=["status", "checked_out_by", "checked_out_at", "updated_at"])
    record(user, "submit", document, {"steps": len(chain)}, request)
    reviewers = [s.approver for s in document.approval_steps.filter(type="review").select_related("approver")]
    notify("doc_submitted",
           f"[DMS] Review requested: {document.doc_number}",
           f"{document.doc_number} — {document.title_en} has been submitted for your review.",
           reviewers)
    return document


def _advance_after_review(document):
    pending_reviews = document.approval_steps.filter(type="review").exclude(
        decision__in=["reviewed", "approved"]
    )
    if not pending_reviews.exists() and document.status == "in_review":
        document.status = "pending_approval"
        document.save(update_fields=["status", "updated_at"])


def apply_review(step, decision, comment, user, request=None):
    step.decision = "reviewed" if decision == "approve" else "changes_requested"
    step.comment = comment
    step.save(update_fields=["decision", "comment"])
    record(user, "review", step.document, {"decision": step.decision}, request)
    document = step.document
    if step.decision == "changes_requested":
        # send straight back to the author; cancel the rest of the chain
        document.status = "rejected"
        document.save(update_fields=["status", "updated_at"])
        document.approval_steps.exclude(pk=step.pk).filter(decision="pending").update(
            decision="rejected", comment="Cancelled — changes requested by a reviewer."
        )
        record(user, "reject", document, {"reason": "changes_requested"}, request)
        notify("doc_changes_requested",
               f"[DMS] Changes requested: {document.doc_number}",
               f"A reviewer requested changes on {document.doc_number} — {document.title_en}.\n\n{comment or ''}",
               [document.owner])
    else:
        _advance_after_review(document)
        notify("doc_review_done",
               f"[DMS] Review completed: {document.doc_number}",
               f"{document.doc_number} — {document.title_en} passed review.",
               [document.owner])
        if document.status == "pending_approval":
            approvers = [s.approver for s in document.approval_steps.filter(
                type="approve").select_related("approver")]
            notify("doc_approval_pending",
                   f"[DMS] Approval requested: {document.doc_number}",
                   f"{document.doc_number} — {document.title_en} is awaiting your approval.",
                   approvers)
    return step


def _patch_published_docx(document, version):
    """If the published version is an uploaded .docx, overwrite its controlled cover/
    header fields (rev, effective date, reviewer, approver) with the live DB values."""
    if not version.file or (version.file_type or "").lower() != "docx":
        return
    try:
        from django.core.files.base import ContentFile
        from doc_templates import patch_uploaded_docx

        with version.file.open("rb") as fh:
            original = fh.read()
        patched = patch_uploaded_docx(document, original)
        if patched and patched != original:
            version.file.save(version.file_name, ContentFile(patched), save=False)
            version.file_size = len(patched)
            version.file_hash = hashlib.sha256(patched).hexdigest()
            version.diff_text = _diff_text_from_docx(patched)
            version.save(update_fields=["file", "file_size", "file_hash", "diff_text"])
    except Exception:
        # a failed cosmetic patch must never roll back a publish
        pass


def _diff_text_from_docx(data):
    try:
        import io
        import mammoth
        return mammoth.extract_raw_text(io.BytesIO(data)).value or ""
    except Exception:
        return ""


def apply_approval(step, comment, effective_date, user, request=None):
    from datetime import date

    document = step.document
    version = step.version
    # effective_date may arrive as an ISO string from the API — coerce to a date
    if isinstance(effective_date, str) and effective_date:
        try:
            effective_date = date.fromisoformat(effective_date[:10])
        except ValueError:
            effective_date = None
    step.decision = "approved"
    step.comment = comment
    step.signed_at = timezone.now()
    step.signature_hash = hashlib.sha256(
        f"{user.id}{version.file_hash}{step.signed_at.isoformat()}".encode()
    ).hexdigest()
    step.save(update_fields=["decision", "comment", "signed_at", "signature_hash"])
    record(user, "approve", document, {"version": version.version_label}, request)

    last = not document.approval_steps.filter(type="approve").exclude(decision="approved").exists()
    if last:
        # promote to next major, publish
        new_major = (document.current_version.major if document.current_version else 0) + 1
        version.major = new_major
        version.minor = 0
        version.version_label = f"{new_major}.0"
        version.is_immutable = True
        version.rev = document.rev + 1
        version.save(update_fields=["major", "minor", "version_label", "is_immutable", "rev"])
        document.rev += 1
        document.current_version = version
        document.status = "published"
        document.effective_date = effective_date or timezone.now().date()
        # keep the human-readable (Buddhist-era) raw string in step with the live date,
        # so the docx cover/header patch below shows this revision's effective date.
        document.effective_date_raw = (
            f"{document.effective_date.day:02d}/{document.effective_date.month:02d}/"
            f"{document.effective_date.year + 543}"
        )
        document.review_due_date = document.effective_date + timedelta(
            days=30 * document.category.review_cycle_months
        )
        document.save()
        _patch_published_docx(document, version)
        record(user, "publish", document, {"version": version.version_label}, request)
        # create pending acknowledgements for the controlled distribution list
        for member in document.distribution.all():
            ReadAcknowledgement.objects.get_or_create(
                version=version, user=member, defaults={"acknowledged_at": None}
            )
        notify("doc_published",
               f"[DMS] Published: {document.doc_number} (Rev. {document.rev})",
               f"{document.doc_number} — {document.title_en} has been approved and published, "
               f"effective {document.effective_date}.",
               [document.owner, *document.distribution.all()])
    return step


def apply_rejection(step, comment, user, request=None):
    document = step.document
    step.decision = "rejected"
    step.comment = comment
    step.save(update_fields=["decision", "comment"])
    document.status = "rejected"
    document.save(update_fields=["status", "updated_at"])
    record(user, "reject", document, {"comment": comment}, request)
    notify("doc_rejected",
           f"[DMS] Rejected: {document.doc_number}",
           f"{document.doc_number} — {document.title_en} was rejected by an approver.\n\n{comment or ''}",
           [document.owner])
    return step


def seed_clauses():
    """Idempotently seed the canonical ISO clause master data (kept across resets).

    Also removes malformed/derived clause codes (multi-number combos like '7.2 / 7.6' or
    'ISO/IEC 17025:2017 Clause 8.2') so the picker only shows clean single clauses.
    """
    from django.db.models import Q

    from .clause_data import CLAUSES
    from .models import Clause

    # purge junk codes (contain a slash, the word "Clause", or whitespace)
    Clause.objects.filter(
        Q(code__contains="/") | Q(code__icontains="clause") | Q(code__contains=" ")
    ).delete()

    created = 0
    for standard, items in CLAUSES.items():
        for code, title in items:
            obj, was_created = Clause.objects.get_or_create(
                standard=standard, code=code, defaults={"description": title}
            )
            if was_created:
                created += 1
            elif not obj.description:
                obj.description = title
                obj.save(update_fields=["description"])
    return created


def seed_responsible_parties():
    """Idempotently seed the managed responsible-party enum from a base set plus
    the distinct `responsible` values already present on action-plan items.
    Kept across resets (config-like); never deletes parties referenced by users."""
    from .models import ActionPlanItem, ResponsibleParty

    base = [
        "Quality Manager", "Technical Manager", "EMS Manager", "OH&S Manager",
        "Plant Manager", "Lead Auditor", "Process Owners", "Designated Auditors",
        "ผู้บริหารสูงสุด", "ผู้บริหาร", "ทีมงาน", "ทุกคน", "ทุกแผนก", "Technical Staff",
    ]
    present = [v for v in ActionPlanItem.objects.values_list("responsible", flat=True).distinct() if v]
    created = 0
    for name in sorted(set(base) | set(present)):
        _, was_created = ResponsibleParty.objects.get_or_create(name=name)
        if was_created:
            created += 1
    return created


def seed_notification_settings():
    """Idempotently seed the admin email-notification toggles (config; kept across resets)."""
    from .models import NOTIFICATION_KEYS, NotificationSetting

    created = 0
    for key, label, desc in NOTIFICATION_KEYS:
        _, was_created = NotificationSetting.objects.get_or_create(
            key=key, defaults={"label": label, "description": desc, "enabled": True},
        )
        if was_created:
            created += 1
    return created


def reset_to_initial(source=None):
    """Flush all document data and re-import the ISO source — restores the post-import baseline.

    This clears accidental acknowledgements and any test workflow state (submit/approve/
    obsolete/checkout/access requests). Users and roles are preserved.
    """
    from .models import (
        AccessControlEntry, AccessRequest, ActionPlanItem, AuditLog, Category, Clause,
        Document, SavedSearch, Tag,
    )

    # Full factory reset — but PRESERVE Users/roles and Clauses (managed reference data).
    # Document delete cascades: versions, approval steps, read-acks, doc ACLs, access requests,
    # distribution m2m. Category delete cascades category ACLs.
    Document.objects.all().delete()
    AccessRequest.objects.all().delete()
    AccessControlEntry.objects.all().delete()
    Category.objects.all().delete()
    Tag.objects.all().delete()
    SavedSearch.objects.all().delete()
    AuditLog.objects.all().delete()
    ActionPlanItem.objects.all().delete()
    # Clause.objects intentionally NOT cleared (kept across resets).

    call_command("import_iso_docs", source=source or settings.ISO_SOURCE_DIR)
    seed_clauses()  # ensure the canonical clause master data is present
    call_command("seed_action_plan")  # re-seed action plan items
    seed_responsible_parties()  # ensure managed responsible-party enum is present
    seed_notification_settings()  # ensure notification toggles are present
    from .models import NotificationSetting, ReportSetting, ResponsibleParty
    ReportSetting.get_solo()  # ensure the singleton config row exists
    return {
        "documents": Document.objects.count(),
        "categories": Category.objects.count(),
        "clauses": Clause.objects.count(),
        "action_items": ActionPlanItem.objects.count(),
        "responsible_parties": ResponsibleParty.objects.count(),
        "notification_settings": NotificationSetting.objects.count(),
    }


def seed_demo_data(extra_user=None, standards=None):
    """Create demo documents stuck in each workflow step so every menu/queue has data.

    All demo docs share the area code 'DEMO'; the Reset button removes them (it wipes and
    re-imports). Safe to run repeatedly — existing DEMO docs are cleared first.

    ``standards`` optionally limits which ISO families to generate (e.g. ["ISO9001"]);
    defaults to every standard that has imported documents.

    If ``extra_user`` is given (the person who clicked Generate), also assign one pending
    review and one pending approval to them so their own queues show items immediately.
    """
    from django.contrib.auth import get_user_model
    from django.core.files.base import ContentFile

    from .models import AccessRequest, Category, Document, DocumentVersion

    User = get_user_model()
    users = {u.username: u for u in User.objects.all()}
    author = users.get("author")
    reviewer = users.get("reviewer")
    approver = users.get("approver")
    reader = users.get("reader")
    if not all([author, reviewer, approver, reader]):
        return {"error": "seed users missing; run seed_data first"}

    def _sop_category(standard):
        cat = Category.objects.filter(path__startswith=f"{standard}/SOP").first()
        if cat is None:
            cat, _ = Category.objects.get_or_create(
                standard=standard, path=f"{standard}/SOP",
                defaults={"name": "Demo Procedures", "code": "SOP"},
            )
        return cat

    # seed demo workflow docs for the requested standards (default: all that have docs)
    all_standards = [s for s in ("ISO9001", "ISO14001", "ISO17025", "ISO45001")
                     if Category.objects.filter(standard=s).exists()]
    if standards:
        requested = set(standards)
        standards = [s for s in all_standards if s in requested]
    else:
        standards = all_standards
    if not standards:
        first = Category.objects.first()
        standards = [first.standard if first else "ISO9001"]

    # clear previous demo docs
    Document.objects.filter(area="DEMO").delete()

    counters = {}

    def make_doc(category, title, status="draft"):
        counters[category.standard] = counters.get(category.standard, 0) + 1
        seq = counters[category.standard]
        doc = Document.objects.create(
            doc_number=f"SOP-DEMO-{seq:03d}", standard=category.standard, doc_type="SOP",
            area="DEMO", seq=seq, title_en=title, title_th=f"(เดโม) {title}",
            category=category, owner=author, status="draft",
            description="Demo document for workflow testing.",
        )
        body = f"# {doc.doc_number} {title}\n\nDemo content for testing the {status} state."
        v = DocumentVersion.objects.create(
            document=doc, version_label="0.1", major=0, minor=1, author=author,
            file_name=f"{doc.doc_number}.md", file_type="md",
            file_size=len(body), file_hash=hashlib.sha256(body.encode()).hexdigest(),
            content_text=body, change_summary="Initial draft",
        )
        v.file.save(f"{doc.doc_number}.md", ContentFile(body.encode()), save=True)
        doc.current_version = v
        doc.save(update_fields=["current_version"])
        return doc

    chain = [
        {"order": 1, "type": "review", "approver_id": reviewer.id},
        {"order": 2, "type": "approve", "approver_id": approver.id},
    ]

    # build the full 6-state workflow set under each standard's SOP category
    for standard in standards:
        category = _sop_category(standard)
        label = standard.replace("ISO", "ISO ")

        # 1) draft
        make_doc(category, f"Draft procedure ({label})", "draft")

        # 2) in_review (reviewer queue)
        d = make_doc(category, f"Awaiting review ({label})", "in_review")
        submit_for_review(d, author, chain)

        # 3) pending_approval (approver queue)
        d = make_doc(category, f"Awaiting approval ({label})", "pending_approval")
        submit_for_review(d, author, chain)
        apply_review(d.approval_steps.get(type="review"), "approve", "Looks good", reviewer)

        # 4) rejected
        d = make_doc(category, f"Rejected procedure ({label})", "rejected")
        submit_for_review(d, author, chain)
        apply_rejection(d.approval_steps.get(type="review"), "Needs rework", reviewer)

        # 5) published + controlled distribution (reader gets a pending acknowledgement)
        d = make_doc(category, f"Published with distribution ({label})", "published")
        d.distribution.set([reader.id])
        submit_for_review(d, author, chain)
        apply_review(d.approval_steps.get(type="review"), "approve", "OK", reviewer)
        apply_approval(d.approval_steps.get(type="approve"), "Approved", None, approver)

        # 6) obsolete
        d = make_doc(category, f"Obsolete procedure ({label})", "published")
        submit_for_review(d, author, chain)
        apply_review(d.approval_steps.get(type="review"), "approve", "OK", reviewer)
        apply_approval(d.approval_steps.get(type="approve"), "Approved", None, approver)
        obsolete_document(d, approver)

    default_category = _sop_category(standards[0])

    # 7) pending access request (Admin → Access Requests tab)
    published = Document.objects.filter(area="DEMO", status="published").first()
    if published:
        AccessRequest.objects.create(
            document=published, user=reader, permission="edit",
            reason="Demo: need edit access for testing.",
        )

    # 8) assign a pending review + approval to the current user so THEIR queues show items
    if extra_user is not None and extra_user.username not in ("reviewer", "approver"):
        d = make_doc(default_category, f"Awaiting review (assigned to {extra_user.username})")
        submit_for_review(d, author, [
            {"order": 1, "type": "review", "approver_id": extra_user.id},
            {"order": 2, "type": "approve", "approver_id": approver.id},
        ])
        d = make_doc(default_category, f"Awaiting approval (assigned to {extra_user.username})")
        submit_for_review(d, author, [
            {"order": 1, "type": "review", "approver_id": reviewer.id},
            {"order": 2, "type": "approve", "approver_id": extra_user.id},
        ])
        apply_review(d.approval_steps.get(type="review"), "approve", "OK", reviewer)

    return {"demo_documents": Document.objects.filter(area="DEMO").count()}


def obsolete_document(document, user, request=None):
    document.status = "obsolete"
    document.obsoleted_at = timezone.now()
    document.retention_until = (
        document.obsoleted_at.date()
        + timedelta(days=365 * document.category.retain_years_after_obsolete)
    )
    document.save(update_fields=["status", "obsoleted_at", "retention_until", "updated_at"])
    record(user, "obsolete", document, {}, request)
    notify("doc_obsoleted",
           f"[DMS] Obsoleted: {document.doc_number}",
           f"{document.doc_number} — {document.title_en} has been marked obsolete.",
           [document.owner, *document.distribution.all()])
    return document
