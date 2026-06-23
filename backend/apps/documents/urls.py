from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("documents", views.DocumentViewSet, basename="document")
router.register("versions", views.DocumentVersionViewSet, basename="version")
router.register("approval-steps", views.ApprovalStepViewSet, basename="approval-step")
router.register("categories", views.CategoryViewSet, basename="category")
router.register("clauses", views.ClauseViewSet, basename="clause")
router.register("acl", views.AccessControlViewSet, basename="acl")
router.register("saved-searches", views.SavedSearchViewSet, basename="saved-search")
router.register("access-requests", views.AccessRequestViewSet, basename="access-request")
router.register("action-items", views.ActionPlanItemViewSet, basename="action-item")
router.register("responsible-parties", views.ResponsiblePartyViewSet, basename="responsible-party")

urlpatterns = [
    path("health/", views.health, name="health"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("search/", views.search, name="search"),
    path("tags/", views.tags_list, name="tags"),
    path("admin/audit/", views.GlobalAuditView.as_view(), name="global-audit"),
    path("admin/audit/export/", views.audit_export, name="audit-export"),
    path("admin/report-settings/", views.ReportSettingView.as_view(), name="report-settings"),
    path("admin/notification-settings/", views.NotificationSettingListView.as_view(), name="notification-settings"),
    path("admin/notification-settings/<str:key>/", views.NotificationSettingUpdateView.as_view(), name="notification-setting-update"),
    path("admin/reset/", views.reset_demo, name="reset-demo"),
    path("admin/seed-demo/", views.seed_demo, name="seed-demo"),
    path("review/queue/", views.review_queue, name="review-queue"),
    path("approvals/queue/", views.approval_queue, name="approval-queue"),
    path("", include(router.urls)),
]
