from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from rest_framework_simplejwt.views import TokenRefreshView

urlpatterns = [
    path("admin/", admin.site.urls),
    # Auth
    path("api/auth/token/", include("apps.accounts.urls")),
    path("api/auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    # DMS modules
    path("api/", include("apps.documents.urls")),
    path("api/accounts/", include("apps.accounts.urls_admin")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
