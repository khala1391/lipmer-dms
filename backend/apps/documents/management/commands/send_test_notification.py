"""
Send a single test notification email (HTML, same template as the live emails)
to verify SMTP works end-to-end.

Usage:
    python manage.py send_test_notification --to khala1391@gmail.com
    python manage.py send_test_notification --to a@b.com --key doc_published
"""
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Send one test notification email to verify SMTP / preview the live format."

    def add_arguments(self, parser):
        parser.add_argument("--to", required=True, help="Recipient email address")
        parser.add_argument("--key", default="doc_published", help="Notification key (for the wording)")

    def handle(self, *args, **options):
        from apps.documents.email_templates import render_email

        to = options["to"]
        subject = "[DMS] Test notification — Published: SOP-PRO-001 (Rev. 2)"
        lines = [
            "This is a TEST email from Lipmer DMS to confirm email delivery is working.",
            "SOP-PRO-001 — Procurement & Contractor Control has been approved and published, "
            "effective 2026-07-01.",
            f"Notification key: {options['key']}",
        ]
        html = render_email(subject, lines)
        self.stdout.write(f"EMAIL_BACKEND = {settings.EMAIL_BACKEND}")
        self.stdout.write(f"From {settings.DEFAULT_FROM_EMAIL} -> {to}")
        sent = send_mail(
            subject, "\n\n".join(lines), None, [to],
            fail_silently=False, html_message=html,
        )
        if sent:
            self.stdout.write(self.style.SUCCESS(f"Sent {sent} message to {to}."))
        else:
            self.stdout.write(self.style.WARNING("send_mail returned 0 — not delivered."))
