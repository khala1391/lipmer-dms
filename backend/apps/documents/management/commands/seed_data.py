from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.accounts.models import Role, UserRole

User = get_user_model()

# Role → fixed capability description (Option A: permissions are predefined in code,
# see apps.accounts.models.ROLE_PERMISSIONS). Descriptions are shown in Admin → Roles.
ROLE_DESCRIPTIONS = {
    "Administrator": (
        "System owner. Full access to everything: manage users & roles, configure categories, "
        "retention and access control, view the global audit log, archive documents, plus all "
        "Document Controller capabilities. Also runs Reset / Generate demo data."
    ),
    "DocumentController": (
        "Custodian of the controlled-document system (ISO document-control function). Defines "
        "categories & numbering, sets default approval chains, manages retention policies, grants/"
        "revokes access (ACL) and distribution lists, approves access requests, obsoletes "
        "documents, and oversees review-due and acknowledgement compliance. Cannot manage users."
    ),
    "Author": (
        "Writes and maintains document content. Creates documents, edits drafts, checks documents "
        "out/in (uploads new versions), submits for review, restores previous versions, and "
        "responds to rejections. Cannot review or approve."
    ),
    "Reviewer": (
        "Performs technical/quality review before approval. Reads assigned documents, adds review "
        "comments and recommends approve or changes-requested. Cannot finalize (publish) a document."
    ),
    "Approver": (
        "Authorizes release. Approves (with e-signature) or rejects documents in their approval "
        "steps and sets the effective date. Approval promotes the version to a new major revision "
        "and publishes it."
    ),
    "Reader": (
        "Consumes controlled documents. Views and downloads published documents within their access "
        "scope, searches, and acknowledges that they have read a version. No editing or approval "
        "rights; may submit an access request for more permissions."
    ),
    "ActionPlanManager": (
        "Manages the ISO Action Plan calendar. Creates, edits and deletes action-plan items "
        "(activities, audits, training, monitoring schedules) and sets their due dates. No "
        "document review/approval workflow rights. Assigned by default to Approvers and Administrators."
    ),
}
ROLES = list(ROLE_DESCRIPTIONS.keys())

# Credentials come from the shared single source of truth (also used by password-reset).
from apps.accounts.defaults import DEFAULT_USERS  # noqa: E402

USERS = [(u, pw, roles, is_super) for u, (pw, roles, is_super) in DEFAULT_USERS.items()]


class Command(BaseCommand):
    help = "Seed built-in roles and test users."

    def handle(self, *args, **options):
        role_objs = {}
        for name in ROLES:
            role, _ = Role.objects.get_or_create(
                name=name, defaults={"is_builtin": True, "is_active": True}
            )
            # keep descriptions in sync on every seed run
            role.description = ROLE_DESCRIPTIONS[name]
            role.is_builtin = True
            role.save(update_fields=["description", "is_builtin"])
            role_objs[name] = role
        self.stdout.write(self.style.SUCCESS(f"Roles: {', '.join(role_objs)}"))

        for username, password, roles, is_super in USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "email": f"{username}@lipmer.local",
                    "is_staff": is_super,
                    "is_superuser": is_super,
                },
            )
            if created:
                user.set_password(password)
                user.is_staff = is_super
                user.is_superuser = is_super
                user.save()
            UserRole.objects.filter(user=user).delete()
            for r in roles:
                UserRole.objects.get_or_create(user=user, role=role_objs[r])
            self.stdout.write(f"  user {username} ({', '.join(roles)})")

        from apps.documents.services import seed_clauses, seed_notification_settings
        n = seed_clauses()
        self.stdout.write(self.style.SUCCESS(f"Clauses seeded (+{n})."))
        ns = seed_notification_settings()
        self.stdout.write(self.style.SUCCESS(f"Notification settings seeded (+{ns})."))
        self.stdout.write(self.style.SUCCESS("Seed complete."))
