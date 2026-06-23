from django.contrib import admin

from .models import (
    AccessControlEntry,
    ApprovalStep,
    AuditLog,
    Category,
    Document,
    DocumentVersion,
    ReadAcknowledgement,
    Tag,
)


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("doc_number", "title_en", "standard", "doc_type", "status", "rev")
    list_filter = ("standard", "doc_type", "status")
    search_fields = ("doc_number", "title_en", "title_th")


admin.site.register(Category)
admin.site.register(DocumentVersion)
admin.site.register(ApprovalStep)
admin.site.register(AccessControlEntry)
admin.site.register(ReadAcknowledgement)
admin.site.register(Tag)
admin.site.register(AuditLog)
