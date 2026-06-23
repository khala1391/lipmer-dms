"""Shared HTML email rendering for DMS notifications.

`render_email(subject, lines, action_url=None)` returns the HTML body used by
both the live sender (services.notify) and the preview command, so the real
emails match the reviewed examples.
"""
from django.utils.html import escape


def render_email(subject, lines, action_url="#", action_label="Open in DMS"):
    """Return a branded HTML email body.

    `lines` is a list of paragraph strings (already plain text; will be escaped).
    """
    body_paras = "".join(
        f"<p style='margin:0 0 12px;font-size:14px;color:#333;line-height:1.6'>{escape(ln)}</p>"
        for ln in lines if ln
    )
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{escape(subject)}</title></head>
<body style="margin:0;background:#f0f2f5;font-family:Segoe UI,Arial,sans-serif;padding:24px">
  <div style="max-width:600px;margin:0 auto;background:#fff;border:1px solid #e8e8e8;border-radius:8px;overflow:hidden">
    <div style="background:#1f3a93;color:#fff;padding:16px 24px">
      <div style="font-size:18px;font-weight:700">Lipmer DMS</div>
      <div style="font-size:12px;opacity:.85">ISO Document Management System</div>
    </div>
    <div style="padding:24px">
      <div style="font-size:16px;font-weight:600;color:#1f3a93;margin-bottom:16px">{escape(subject)}</div>
      {body_paras}
      <a href="{escape(action_url)}" style="display:inline-block;margin-top:8px;background:#1f3a93;color:#fff;
        text-decoration:none;padding:10px 18px;border-radius:6px;font-size:14px">{escape(action_label)}</a>
    </div>
    <div style="padding:14px 24px;background:#fafafa;border-top:1px solid #eee;font-size:11px;color:#aaa">
      This is an automated message from Lipmer DMS. You receive it because your notification
      preferences include this event. Manage these in Admin &rarr; Notifications.
    </div>
  </div>
</body></html>"""
