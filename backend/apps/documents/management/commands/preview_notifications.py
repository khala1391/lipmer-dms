"""
Render an HTML example of every notification email to a local folder so the
format can be reviewed without sending. One file per NOTIFICATION_KEY plus an
index.html linking them all.

Usage:
    python manage.py preview_notifications
    python manage.py preview_notifications --out /app/notification_previews
"""
import os

from django.core.management.base import BaseCommand

from apps.documents.models import NOTIFICATION_KEYS

# Sample context shared across the examples (a plausible gold-refinery document).
SAMPLE = {
    "doc_number": "SOP-PRO-001",
    "title_en": "Procurement & Contractor Control",
    "rev": 2,
    "effective_date": "2026-07-01",
    "owner": "author",
    "actor": "reviewer",
    "approver": "approver",
    "requester": "reader",
    "permission": "edit",
    "comment": "Section 6.2 needs the updated supplier-qualification checklist before approval.",
    "reason": "I need edit access to update the contractor pre-qualification form.",
}

# Per-key subject + body (mirrors services.notify / tasks.py wording), plus a
# short human description of when it fires and who receives it.
def _examples(s):
    return {
        "doc_submitted": {
            "to": "Assigned reviewer(s)",
            "when": "A document is submitted and enters review.",
            "subject": f"[DMS] Review requested: {s['doc_number']}",
            "lines": [
                f"{s['doc_number']} — {s['title_en']} has been submitted for your review.",
                "Please open the Review queue to add your comments and recommend approve or changes.",
            ],
        },
        "doc_review_done": {
            "to": "Document owner",
            "when": "A reviewer approves (review step passes).",
            "subject": f"[DMS] Review completed: {s['doc_number']}",
            "lines": [f"{s['doc_number']} — {s['title_en']} passed review."],
        },
        "doc_changes_requested": {
            "to": "Document owner",
            "when": "A reviewer requests changes (document returns to the author).",
            "subject": f"[DMS] Changes requested: {s['doc_number']}",
            "lines": [
                f"A reviewer requested changes on {s['doc_number']} — {s['title_en']}.",
                s["comment"],
            ],
        },
        "doc_approval_pending": {
            "to": "Approver(s)",
            "when": "A document clears review and reaches the approval step.",
            "subject": f"[DMS] Approval requested: {s['doc_number']}",
            "lines": [f"{s['doc_number']} — {s['title_en']} is awaiting your approval."],
        },
        "doc_published": {
            "to": "Owner + controlled distribution list",
            "when": "An approver gives final approval and the version is published.",
            "subject": f"[DMS] Published: {s['doc_number']} (Rev. {s['rev']})",
            "lines": [
                f"{s['doc_number']} — {s['title_en']} has been approved and published, "
                f"effective {s['effective_date']}.",
            ],
        },
        "doc_rejected": {
            "to": "Document owner",
            "when": "An approver rejects the document.",
            "subject": f"[DMS] Rejected: {s['doc_number']}",
            "lines": [
                f"{s['doc_number']} — {s['title_en']} was rejected by an approver.",
                s["comment"],
            ],
        },
        "doc_obsoleted": {
            "to": "Owner + distribution list",
            "when": "A published document is marked obsolete.",
            "subject": f"[DMS] Obsoleted: {s['doc_number']}",
            "lines": [f"{s['doc_number']} — {s['title_en']} has been marked obsolete."],
        },
        "review_due_soon": {
            "to": "Document owner",
            "when": "Scheduled task: a published document's review is due within 60 days.",
            "subject": f"[DMS] Review due: {s['doc_number']}",
            "lines": [
                f"{s['doc_number']} — {s['title_en']} is due for review on {s['effective_date']}.",
            ],
        },
        "ack_pending": {
            "to": "Distribution recipient",
            "when": "Scheduled task: a user has an unacknowledged published version.",
            "subject": f"[DMS] Please acknowledge {s['doc_number']}",
            "lines": [
                f"You have not yet acknowledged {s['doc_number']} v{s['rev']}.0.",
                "Please open the document and confirm you have read this version.",
            ],
        },
        "access_requested": {
            "to": "Document controllers",
            "when": "A user submits an access request.",
            "subject": f"[DMS] Access requested: {s['doc_number']}",
            "lines": [
                f"{s['requester']} requested '{s['permission']}' access to "
                f"{s['doc_number']} — {s['title_en']}.",
                s["reason"],
            ],
        },
        "access_decided": {
            "to": "The requester",
            "when": "A controller approves or denies an access request.",
            "subject": f"[DMS] Access request approved: {s['doc_number']}",
            "lines": [
                f"Your request for '{s['permission']}' access to {s['doc_number']} "
                f"— {s['title_en']} was approved.",
            ],
        },
    }


def _html(label, meta, ex):
    body_paras = "".join(f"<p style='margin:0 0 12px;font-size:14px;color:#333;line-height:1.6'>{ln}</p>"
                         for ln in ex["lines"])
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{ex['subject']}</title></head>
<body style="margin:0;background:#f0f2f5;font-family:Segoe UI,Arial,sans-serif;padding:24px">
  <div style="max-width:600px;margin:0 auto;background:#fff;border:1px solid #e8e8e8;border-radius:8px;overflow:hidden">
    <div style="background:#1f3a93;color:#fff;padding:16px 24px">
      <div style="font-size:18px;font-weight:700">Lipmer DMS</div>
      <div style="font-size:12px;opacity:.85">ISO Document Management System</div>
    </div>
    <div style="padding:8px 24px;background:#fafafa;border-bottom:1px solid #eee;font-size:12px;color:#888">
      Notification: <b>{label}</b> &nbsp;·&nbsp; To: {meta['to']} &nbsp;·&nbsp; Fires when: {meta['when']}
    </div>
    <div style="padding:24px">
      <div style="font-size:12px;color:#888;margin-bottom:4px">Subject</div>
      <div style="font-size:16px;font-weight:600;color:#1f3a93;margin-bottom:16px">{ex['subject']}</div>
      {body_paras}
      <a href="#" style="display:inline-block;margin-top:8px;background:#1f3a93;color:#fff;
        text-decoration:none;padding:10px 18px;border-radius:6px;font-size:14px">Open in DMS</a>
    </div>
    <div style="padding:14px 24px;background:#fafafa;border-top:1px solid #eee;font-size:11px;color:#aaa">
      This is an automated message from Lipmer DMS. You receive it because your notification
      preferences include this event. Manage these in Admin → Notifications.
    </div>
  </div>
</body></html>"""


class Command(BaseCommand):
    help = "Render HTML examples of every notification email to a local folder."

    def add_arguments(self, parser):
        parser.add_argument("--out", default="/app/notification_previews",
                            help="Output directory for the HTML examples")

    def handle(self, *args, **options):
        out = options["out"]
        os.makedirs(out, exist_ok=True)
        examples = _examples(SAMPLE)
        labels = {k: lbl for k, lbl, _ in NOTIFICATION_KEYS}

        index_rows = []
        for key, _label, _desc in NOTIFICATION_KEYS:
            ex = examples.get(key)
            if not ex:
                continue
            label = labels.get(key, key)
            html = _html(label, ex, ex)
            fname = f"{key}.html"
            with open(os.path.join(out, fname), "w", encoding="utf-8") as f:
                f.write(html)
            index_rows.append(
                f"<tr><td style='padding:8px;border-bottom:1px solid #eee'>"
                f"<a href='{fname}'>{label}</a></td>"
                f"<td style='padding:8px;border-bottom:1px solid #eee;color:#666'>{ex['to']}</td>"
                f"<td style='padding:8px;border-bottom:1px solid #eee;color:#888'>{ex['when']}</td></tr>"
            )

        index = f"""<!doctype html><html><head><meta charset="utf-8"><title>DMS Notification Examples</title></head>
<body style="font-family:Segoe UI,Arial,sans-serif;max-width:820px;margin:32px auto;color:#222">
  <h2 style="color:#1f3a93">Lipmer DMS — Notification Email Examples</h2>
  <p style="color:#666">Sample rendering of every notification. Click a name to preview its email.</p>
  <table style="width:100%;border-collapse:collapse;font-size:14px">
    <tr style="text-align:left;background:#1f3a93;color:#fff">
      <th style="padding:8px">Notification</th><th style="padding:8px">Recipient</th><th style="padding:8px">Fires when</th></tr>
    {''.join(index_rows)}
  </table>
</body></html>"""
        with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
            f.write(index)

        self.stdout.write(self.style.SUCCESS(
            f"Wrote {len(index_rows)} examples + index.html to {out}"))
