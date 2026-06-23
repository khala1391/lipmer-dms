"""Scheduled (Celery beat) and async tasks for the DMS."""
import logging
from datetime import timedelta

from celery import shared_task
from django.core.mail import send_mail
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(name="dms.check_review_due")
def check_review_due():
    """Flag/notify published documents whose review is due within 60 days."""
    from .models import Document

    horizon = timezone.now().date() + timedelta(days=60)
    from .models import NotificationSetting

    notify_on = NotificationSetting.is_enabled("review_due_soon")
    due = Document.objects.filter(
        status="published", review_due_date__isnull=False, review_due_date__lte=horizon
    ).select_related("owner")
    count = 0
    for doc in due:
        count += 1
        logger.info("Review due soon: %s (due %s)", doc.doc_number, doc.review_due_date)
        if notify_on and doc.owner and doc.owner.email:
            send_mail(
                subject=f"[DMS] Review due: {doc.doc_number}",
                message=f"{doc.doc_number} — {doc.title_en} is due for review on {doc.review_due_date}.",
                from_email=None,
                recipient_list=[doc.owner.email],
                fail_silently=True,
            )
    return f"review_due_checked={count}"


@shared_task(name="dms.check_pending_acknowledgements")
def check_pending_acknowledgements():
    """Remind users who have an assigned-but-unacknowledged published version."""
    from .models import ReadAcknowledgement

    from .models import NotificationSetting

    notify_on = NotificationSetting.is_enabled("ack_pending")
    pending = ReadAcknowledgement.objects.filter(
        acknowledged_at__isnull=True, version__document__status="published"
    ).select_related("user", "version__document")
    count = 0
    for ack in pending:
        count += 1
        if notify_on and ack.user.email:
            send_mail(
                subject=f"[DMS] Please acknowledge {ack.version.document.doc_number}",
                message=f"You have not yet acknowledged {ack.version.document.doc_number} "
                f"v{ack.version.version_label}.",
                from_email=None,
                recipient_list=[ack.user.email],
                fail_silently=True,
            )
    return f"pending_acks={count}"


@shared_task(name="dms.apply_retention_policy")
def apply_retention_policy():
    """Archive obsolete documents whose retention period has passed."""
    from .models import AuditLog, Document

    today = timezone.now().date()
    expired = Document.objects.filter(
        status="obsolete", retention_until__isnull=False, retention_until__lte=today
    )
    count = 0
    for doc in expired:
        doc.status = "archived"
        doc.save(update_fields=["status", "updated_at"])
        AuditLog.objects.create(
            actor=None, action="archive", entity_type="Document", entity_id=doc.id,
            detail={"reason": "retention period reached"},
        )
        count += 1
    return f"archived={count}"
