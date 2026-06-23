import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models

# Capability codes per built-in role. Roles are additive (a user gets the union).
# Mirrors DMS/04_roles_permissions/00_rbac_matrix.csv (condensed to capability groups).
ROLE_PERMISSIONS = {
    "Administrator": ["*"],  # everything
    "DocumentController": [
        "category.manage", "retention.manage", "acl.manage", "distribution.manage",
        "doc.create", "doc.edit", "doc.checkout", "doc.submit", "doc.obsolete",
        "doc.review", "doc.approve", "version.restore", "audit.view_doc",
        "doc.read", "doc.download", "doc.acknowledge", "search", "action_plan.manage",
    ],
    "ActionPlanManager": ["action_plan.manage", "doc.read", "search"],
    "Author": [
        "doc.create", "doc.edit", "doc.checkout", "doc.submit", "version.restore",
        "doc.read", "doc.download", "doc.acknowledge", "search", "audit.view_doc",
    ],
    "Reviewer": [
        "doc.review", "doc.read", "doc.download", "doc.acknowledge", "search",
        "audit.view_doc",
    ],
    "Approver": [
        "doc.approve", "doc.read", "doc.download", "doc.acknowledge", "search",
        "audit.view_doc",
    ],
    "Reader": ["doc.read", "doc.download", "doc.acknowledge", "search"],
}


class Role(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_builtin = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "roles"
        ordering = ["name"]

    def __str__(self):
        return self.name


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name_th = models.CharField(max_length=200, blank=True)
    department = models.CharField(max_length=100, blank=True)
    position = models.CharField(max_length=100, blank=True)
    responsible_party = models.ForeignKey(
        "documents.ResponsibleParty", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="users",
    )
    roles = models.ManyToManyField(
        Role, through="UserRole", through_fields=("user", "role"), related_name="users"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "users"

    def role_names(self):
        return list(self.roles.values_list("name", flat=True))

    def get_permission_codes(self):
        codes = set()
        for name in self.role_names():
            perms = ROLE_PERMISSIONS.get(name, [])
            if "*" in perms or self.is_superuser:
                return {"*"}
            codes.update(perms)
        if self.is_superuser:
            return {"*"}
        return codes

    def has_perm_code(self, code: str) -> bool:
        codes = self.get_permission_codes()
        return "*" in codes or code in codes


class UserRole(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    role = models.ForeignKey(Role, on_delete=models.CASCADE)
    assigned_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="roles_assigned"
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_roles"
        unique_together = [("user", "role")]
