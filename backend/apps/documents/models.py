import uuid

from django.conf import settings
from django.db import models

# ── Controlled vocabulary conforming to the existing ISO document scheme ──
# See ISO/<STANDARD>/<TYPE>/<CODE>.md and ISO/ISO17025/document_master_list.md
STANDARDS = [
    ("ISO9001", "ISO 9001:2015"),
    ("ISO14001", "ISO 14001:2015"),
    ("ISO17025", "ISO/IEC 17025:2017"),
    ("ISO45001", "ISO 45001:2018"),
    ("CORP", "Corporate Documents"),  # non-ISO organizational docs (เอกสารองค์กร)
]

# Document type = hierarchy level (QMS = narrative system docs, not controlled records)
DOC_TYPES = [
    ("QM", "Quality Manual"),       # Level 1
    ("SOP", "Standard Operating Procedure"),  # Level 2
    ("TM", "Test Method"),          # Level 3
    ("TMV", "Method Validation"),   # Level 3
    ("WI", "Work Instruction"),     # Level 3
    ("FM", "Form / Record"),        # Level 4
    ("QMS", "QMS Narrative"),       # supporting
    ("DOC", "Master List / Other"),
    # ── CORP (เอกสารองค์กร, non-ISO) ──
    ("POL", "Policy / นโยบาย"),                 # Level 1
    ("MAN", "Manual / คู่มือ"),                  # Level 2
    ("REG", "Regulation / ระเบียบ"),             # Level 2
    ("BYL", "Bylaw / ข้อบังคับ"),                # Level 2
    ("ANN", "Announcement / ประกาศ"),           # Level 3
    ("ORD", "Order·Directive / คำสั่ง"),         # Level 3
    ("MEMO", "Memo / บันทึกข้อความ"),            # Level 3
    ("CIR", "Circular / หนังสือเวียน"),          # Level 3
    ("CTR", "Contract / สัญญา"),                # Level 4
    ("APV", "Approval Form / ใบอนุมัติ"),        # Level 4
    ("MOM", "Minutes of Meeting / รายงานประชุม"), # Level 4
    ("POA", "Power of Attorney / หนังสือมอบอำนาจ"), # Level 4
]
DOC_TYPE_LEVEL = {
    "QM": 1, "SOP": 2, "TM": 3, "TMV": 3, "WI": 3, "FM": 4, "QMS": 2, "DOC": 0,
    # CORP
    "POL": 1, "MAN": 2, "REG": 2, "BYL": 2,
    "ANN": 3, "ORD": 3, "MEMO": 3, "CIR": 3,
    "CTR": 4, "APV": 4, "MOM": 4, "POA": 4,
}

STATUSES = [
    ("draft", "Draft"),
    ("in_review", "In Review"),
    ("pending_approval", "Pending Approval"),
    ("rejected", "Rejected"),
    ("published", "Published"),
    ("obsolete", "Obsolete"),
    ("archived", "Archived"),
]

PERMISSIONS = [
    ("read", "Read"), ("download", "Download"), ("edit", "Edit"),
    ("review", "Review"), ("approve", "Approve"), ("manage", "Manage"),
]


class Category(models.Model):
    """Tree node: Standard (root) → DocType → Area. Documents attach to a leaf."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE,
                               related_name="children")
    standard = models.CharField(max_length=12, choices=STANDARDS)
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=40)          # e.g. SOP, SOP-QMS, ICP
    path = models.CharField(max_length=255, db_index=True)  # e.g. ISO17025/SOP/QMS
    review_cycle_months = models.PositiveIntegerField(default=12)
    retain_years_after_obsolete = models.PositiveIntegerField(default=3)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "categories"
        ordering = ["path"]
        unique_together = [("standard", "path")]

    def __str__(self):
        return self.path


class Clause(models.Model):
    """Managed ISO clause enum (per standard) — selectable when creating documents."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    standard = models.CharField(max_length=12, choices=STANDARDS)
    code = models.CharField(max_length=40)          # e.g. 8.3, 7.5.2
    description = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "clauses"
        ordering = ["standard", "code"]
        unique_together = [("standard", "code")]

    def __str__(self):
        return f"{self.standard} {self.code}"


class Tag(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=60, unique=True)

    class Meta:
        db_table = "tags"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Document(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    doc_number = models.CharField(max_length=50)  # e.g. SOP-QMS-001 (unique per standard)
    standard = models.CharField(max_length=12, choices=STANDARDS)
    doc_type = models.CharField(max_length=8, choices=DOC_TYPES)
    area = models.CharField(max_length=20, blank=True)         # e.g. QMS, ICP
    seq = models.PositiveIntegerField(default=1)
    title_en = models.CharField(max_length=300)
    title_th = models.CharField(max_length=300, blank=True)
    description = models.TextField(blank=True)
    clause = models.CharField(max_length=40, blank=True)       # ISO clause ref
    sop_ref = models.CharField(max_length=120, blank=True)     # legacy referenced SOP code(s)
    references = models.ManyToManyField(  # associated records / referenced documents (same family)
        "self", symmetrical=False, blank=True, related_name="referenced_by"
    )

    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="documents")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                              related_name="owned_documents")
    status = models.CharField(max_length=20, choices=STATUSES, default="draft")
    rev = models.PositiveIntegerField(default=0)               # ISO Rev. number
    current_version = models.ForeignKey("DocumentVersion", null=True, blank=True,
                                        on_delete=models.SET_NULL, related_name="+")
    effective_date = models.DateField(null=True, blank=True)
    effective_date_raw = models.CharField(max_length=20, blank=True)  # original e.g. 11/05/2569
    review_due_date = models.DateField(null=True, blank=True)
    obsoleted_at = models.DateTimeField(null=True, blank=True)
    retention_until = models.DateField(null=True, blank=True)

    checked_out_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name="+")
    checked_out_at = models.DateTimeField(null=True, blank=True)

    tags = models.ManyToManyField(Tag, blank=True, related_name="documents")
    distribution = models.ManyToManyField(  # controlled distribution: users who must acknowledge
        settings.AUTH_USER_MODEL, blank=True, related_name="distributed_documents"
    )
    source_path = models.CharField(max_length=400, blank=True)  # original ISO/.. path if imported
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "documents"
        ordering = ["doc_number"]
        unique_together = [("standard", "doc_number")]
        indexes = [
            models.Index(fields=["standard", "doc_type"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.doc_number} {self.title_en}"

    @property
    def level(self):
        return DOC_TYPE_LEVEL.get(self.doc_type, 0)


class DocumentVersion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="versions")
    version_label = models.CharField(max_length=10)   # 0.1, 1.0, 2.0
    major = models.PositiveIntegerField(default=0)
    minor = models.PositiveIntegerField(default=1)
    rev = models.PositiveIntegerField(default=0)
    file = models.FileField(upload_to="documents/%Y/%m/", null=True, blank=True)
    file_name = models.CharField(max_length=300, blank=True)
    file_type = models.CharField(max_length=20, blank=True)
    file_size = models.BigIntegerField(default=0)
    file_hash = models.CharField(max_length=64, blank=True)   # SHA-256
    content_text = models.TextField(blank=True)               # markdown body — source for the docx renderer
    diff_text = models.TextField(blank=True)                   # plain extracted text — for version compare / search
    change_summary = models.TextField(blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    is_immutable = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "document_versions"
        ordering = ["-created_at"]
        unique_together = [("document", "version_label")]

    def __str__(self):
        return f"{self.document.doc_number} v{self.version_label}"


class ApprovalStep(models.Model):
    DECISIONS = [
        ("pending", "Pending"), ("reviewed", "Reviewed"), ("approved", "Approved"),
        ("rejected", "Rejected"), ("changes_requested", "Changes Requested"),
    ]
    TYPES = [("review", "Review"), ("approve", "Approve")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="approval_steps")
    version = models.ForeignKey(DocumentVersion, on_delete=models.CASCADE, related_name="approval_steps")
    step_order = models.PositiveIntegerField(default=1)
    type = models.CharField(max_length=10, choices=TYPES)
    approver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decision = models.CharField(max_length=20, choices=DECISIONS, default="pending")
    comment = models.TextField(blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    signature_hash = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "approval_steps"
        ordering = ["step_order", "created_at"]


class AccessControlEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(Document, null=True, blank=True, on_delete=models.CASCADE,
                                 related_name="acl")
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.CASCADE,
                                 related_name="acl")
    role = models.ForeignKey("accounts.Role", null=True, blank=True, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE)
    permission = models.CharField(max_length=10, choices=PERMISSIONS)

    class Meta:
        db_table = "access_control_entries"


class ReadAcknowledgement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(DocumentVersion, on_delete=models.CASCADE, related_name="acknowledgements")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    acknowledged_at = models.DateTimeField(null=True, blank=True)  # null = pending (assigned but not yet read)

    class Meta:
        db_table = "read_acknowledgements"
        unique_together = [("version", "user")]


class DocumentDistribution(models.Model):
    """A controlled-copy distribution row (copy no. / holder / location) printed in the
    document's distribution table. Separate from the `distribution` M2M (ack recipients)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="distribution_rows")
    copy_no = models.CharField(max_length=20, blank=True)
    holder = models.CharField(max_length=200, blank=True)
    location = models.CharField(max_length=200, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "document_distribution"
        ordering = ["order", "copy_no"]


class AccessRequest(models.Model):
    STATUS = [("pending", "Pending"), ("approved", "Approved"), ("denied", "Denied")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="access_requests")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    permission = models.CharField(max_length=10, choices=PERMISSIONS, default="read")
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="pending")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "access_requests"
        ordering = ["-created_at"]


class SavedSearch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="saved_searches")
    name = models.CharField(max_length=100)
    query_params = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "saved_searches"
        ordering = ["name"]


class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=30)
    entity_type = models.CharField(max_length=50)
    entity_id = models.UUIDField(null=True, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_log"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["entity_type", "entity_id"])]


class ActionPlanItem(models.Model):
    """A trackable activity/task derived from the ISO QMS plans (per standard).

    Seeded from the QMS narrative tables (Gap Analysis, training plan, internal
    audit schedule, QC/calibration schedules, KPI, etc.) and editable thereafter.
    """
    CATEGORIES = [
        ("gap_analysis", "Gap Analysis"),
        ("implementation", "Implementation"),
        ("training", "Training"),
        ("internal_audit", "Internal Audit"),
        ("management_review", "Management Review"),
        ("quality_control", "Quality Control"),
        ("calibration", "Calibration/Equipment"),
        ("capa", "CAPA/Improvement"),
        ("monitoring", "Monitoring/Reporting"),
        ("risk", "Risk"),
        ("other", "Other"),
    ]
    STATUSES = [
        ("planned", "Planned"),
        ("in_progress", "In Progress"),
        ("done", "Done"),
        ("overdue", "Overdue"),
        ("cancelled", "Cancelled"),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    standard = models.CharField(max_length=12, choices=STANDARDS)
    category = models.CharField(max_length=24, choices=CATEGORIES, default="other")
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    clause_ref = models.CharField(max_length=80, blank=True)   # "8.8" or "4.1, 4.2, 5"
    responsible = models.CharField(max_length=120, blank=True)  # free-text role
    frequency = models.CharField(max_length=60, blank=True)    # "รายเดือน","Q1","≥2/ปี"
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=STATUSES, default="planned")
    source_doc = models.CharField(max_length=120, blank=True)  # provenance e.g. "QMS-04 §3.2"
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="action_items",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "action_plan_items"
        ordering = ["standard", "due_date", "category"]
        indexes = [
            models.Index(fields=["standard", "status"]),
            models.Index(fields=["due_date"]),
        ]

    def __str__(self):
        return f"[{self.standard}] {self.title}"


class ResponsibleParty(models.Model):
    """Managed enum of responsible roles/parties used by the Action Plan
    (and, in a later phase, email notifications)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "responsible_parties"
        ordering = ["name"]

    def __str__(self):
        return self.name


class ReportSetting(models.Model):
    """Singleton holding the configurable PDF report letterhead."""
    header = models.CharField(max_length=200, default="Lipmer DMS")
    sub_header = models.CharField(max_length=200, default="ISO Document Management System")
    address = models.CharField(max_length=300, blank=True, default="")
    contact = models.CharField(max_length=200, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "report_settings"

    @classmethod
    def get_solo(cls):
        obj = cls.objects.first()
        if obj is None:
            obj = cls.objects.create()
        return obj


# Admin-controlled email notification toggles. Grouped by key prefix in the UI:
# doc_* = document workflow, review_/ack_ = scheduled reminders, access_ = access requests.
NOTIFICATION_KEYS = [
    ("doc_submitted",         "Submitted for Review",   "Notify assigned reviewers when a document enters review"),
    ("doc_review_done",       "Review Completed",       "Notify owner/next approver when a reviewer approves"),
    ("doc_changes_requested", "Changes Requested",      "Notify owner when a reviewer requests changes (document rejected)"),
    ("doc_approval_pending",  "Awaiting Approval",      "Notify approvers when a document reaches the approval step"),
    ("doc_published",         "Document Published",     "Notify owner and distribution list when a document is approved/published"),
    ("doc_rejected",          "Document Rejected",      "Notify owner when an approver rejects a document"),
    ("doc_obsoleted",         "Document Obsoleted",     "Notify owner/distribution when a document is obsoleted"),
    ("review_due_soon",       "Review Due Soon",        "Reminder to the owner when a published document's review is due within 60 days"),
    ("ack_pending",           "Acknowledgement Pending", "Reminder to users with an unacknowledged published version"),
    ("access_requested",      "Access Requested",       "Notify document controllers when a user submits an access request"),
    ("access_decided",        "Access Request Decided", "Notify the requester when their access request is approved/denied"),
]


class NotificationSetting(models.Model):
    """Admin-controlled email notification toggles."""
    key = models.CharField(max_length=100, unique=True)
    label = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "notification_settings"
        ordering = ["key"]

    def __str__(self):
        return self.key

    @classmethod
    def is_enabled(cls, key: str) -> bool:
        obj = cls.objects.filter(key=key).first()
        return obj.enabled if obj else True
