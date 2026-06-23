from rest_framework import serializers

from .models import (
    AccessControlEntry,
    AccessRequest,
    ActionPlanItem,
    ApprovalStep,
    AuditLog,
    Category,
    Clause,
    Document,
    DocumentVersion,
    NotificationSetting,
    ReportSetting,
    ResponsibleParty,
    SavedSearch,
    Tag,
)


class ClauseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Clause
        fields = ["id", "standard", "code", "description"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "parent", "standard", "name", "code", "path",
                  "review_cycle_months", "retain_years_after_obsolete"]
        read_only_fields = ["path"]
        extra_kwargs = {"standard": {"required": False}}


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ["id", "name"]


class DocumentVersionSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.username", read_only=True)
    is_current = serializers.SerializerMethodField()

    class Meta:
        model = DocumentVersion
        fields = ["id", "version_label", "major", "minor", "rev", "file_name", "file_type",
                  "file_size", "file_hash", "change_summary", "author_name", "is_immutable",
                  "is_current", "created_at"]

    def get_is_current(self, obj):
        return obj.document.current_version_id == obj.id


class ApprovalStepSerializer(serializers.ModelSerializer):
    approver_name = serializers.CharField(source="approver.username", read_only=True)

    class Meta:
        model = ApprovalStep
        fields = ["id", "step_order", "type", "approver", "approver_name", "decision",
                  "comment", "signed_at", "signature_hash", "created_at"]


class DocumentListSerializer(serializers.ModelSerializer):
    owner_name = serializers.CharField(source="owner.username", read_only=True)
    category_path = serializers.CharField(source="category.path", read_only=True)
    current_version_label = serializers.CharField(
        source="current_version.version_label", read_only=True, default=None
    )
    tags = serializers.SlugRelatedField(slug_field="name", many=True, read_only=True)
    level = serializers.IntegerField(read_only=True)
    accessible = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = ["id", "doc_number", "standard", "doc_type", "area", "level", "title_en",
                  "title_th", "status", "rev", "clause", "sop_ref", "owner_name",
                  "category_path", "current_version_label", "effective_date",
                  "effective_date_raw", "review_due_date", "tags", "updated_at",
                  "checked_out_by", "accessible"]

    def get_accessible(self, obj):
        """True if the requesting user has read access. The catalog lists every
        document (metadata) so users can find one and request access; this flag
        lets the UI badge the ones they cannot yet open."""
        readable = self.context.get("readable_ids")
        if readable is None:
            return True  # other callers (no context) — treat as accessible
        return obj.id in readable


class DocumentDetailSerializer(DocumentListSerializer):
    versions = DocumentVersionSerializer(many=True, read_only=True)
    approval_steps = ApprovalStepSerializer(many=True, read_only=True)
    description = serializers.CharField(required=False, allow_blank=True)
    my_permissions = serializers.SerializerMethodField()
    content_text = serializers.SerializerMethodField()
    references = serializers.SerializerMethodField()
    distribution_rows = serializers.SerializerMethodField()
    checked_out_by_me = serializers.SerializerMethodField()

    class Meta(DocumentListSerializer.Meta):
        fields = DocumentListSerializer.Meta.fields + [
            "description", "versions", "approval_steps", "my_permissions",
            "content_text", "source_path", "references", "distribution_rows",
            "checked_out_by_me",
        ]

    def get_checked_out_by_me(self, obj):
        request = self.context.get("request")
        return bool(request and obj.checked_out_by_id == request.user.id)

    def get_distribution_rows(self, obj):
        return [
            {"id": r.id, "copy_no": r.copy_no, "holder": r.holder,
             "location": r.location, "order": r.order}
            for r in obj.distribution_rows.all()
        ]

    def get_references(self, obj):
        return [
            {"id": r.id, "doc_number": r.doc_number, "title_en": r.title_en}
            for r in obj.references.all()
        ]

    def get_my_permissions(self, obj):
        from .services import user_permissions_for
        user = self.context["request"].user
        return sorted(user_permissions_for(user, obj))

    def get_content_text(self, obj):
        # content is gated by read permission, even though metadata is in the catalog
        from .services import can
        user = self.context["request"].user
        if not obj.current_version or not can(user, obj, "read"):
            return ""
        return obj.current_version.content_text


class AuditLogSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.username", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = ["id", "actor_name", "action", "entity_type", "entity_id", "detail", "created_at"]


class AccessControlEntrySerializer(serializers.ModelSerializer):
    role_name = serializers.CharField(source="role.name", read_only=True, default=None)
    user_name = serializers.CharField(source="user.username", read_only=True, default=None)
    category_path = serializers.CharField(source="category.path", read_only=True, default=None)

    class Meta:
        model = AccessControlEntry
        fields = ["id", "document", "category", "category_path", "role", "role_name",
                  "user", "user_name", "permission"]


class SavedSearchSerializer(serializers.ModelSerializer):
    class Meta:
        model = SavedSearch
        fields = ["id", "name", "query_params", "created_at"]
        read_only_fields = ["created_at"]


class AccessRequestSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.username", read_only=True)
    doc_number = serializers.CharField(source="document.doc_number", read_only=True)
    doc_title = serializers.CharField(source="document.title_en", read_only=True)

    class Meta:
        model = AccessRequest
        fields = ["id", "document", "doc_number", "doc_title", "user", "user_name",
                  "permission", "reason", "status", "decided_at", "created_at"]
        read_only_fields = ["user", "status", "decided_at", "created_at"]


class ActionPlanItemSerializer(serializers.ModelSerializer):
    assigned_to_name = serializers.CharField(source="assigned_to.username", read_only=True)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = ActionPlanItem
        fields = ["id", "standard", "category", "title", "description", "clause_ref",
                  "responsible", "frequency", "due_date", "status", "source_doc",
                  "assigned_to", "assigned_to_name", "created_by", "created_by_name",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]


class ResponsiblePartySerializer(serializers.ModelSerializer):
    class Meta:
        model = ResponsibleParty
        fields = ["id", "name", "email", "is_active", "created_at"]
        read_only_fields = ["id", "created_at"]


class ReportSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportSetting
        fields = ["header", "sub_header", "address", "contact", "updated_at"]
        read_only_fields = ["updated_at"]


class NotificationSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationSetting
        fields = ["key", "label", "description", "enabled", "updated_at"]
        read_only_fields = ["key", "label", "description", "updated_at"]

