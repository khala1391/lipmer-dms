"""Default seed credentials — single source of truth for seeding and password reset."""

# username -> (default_password, [role names], is_superuser)
DEFAULT_USERS = {
    "admin": ("Admin@Lipmer2026!", ["Administrator", "ActionPlanManager"], True),
    "doc.controller": ("DocCtrl@2026!", ["DocumentController", "Approver"], False),
    "author": ("Author@2026!", ["Author"], False),
    "reviewer": ("Review@2026!", ["Reviewer"], False),
    "approver": ("Approve@2026!", ["Approver", "ActionPlanManager"], False),
    "reader": ("Reader@2026!", ["Reader"], False),
}

DEFAULT_PASSWORDS = {u: pw for u, (pw, _roles, _super) in DEFAULT_USERS.items()}
