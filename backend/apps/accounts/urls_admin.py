from django.urls import path

from .views import (
    AdminResetPasswordView,
    RoleLiteListView,
    RoleListView,
    UserDetailView,
    UserLiteListView,
    UserListView,
    UserRoleUpdateView,
)

urlpatterns = [
    path("users/", UserListView.as_view(), name="user_list"),
    path("users/<uuid:pk>/", UserDetailView.as_view(), name="user_detail"),
    path("users/<uuid:pk>/roles/", UserRoleUpdateView.as_view(), name="user_roles"),
    path("users/<uuid:pk>/reset-password/", AdminResetPasswordView.as_view(), name="user_reset_pw"),
    path("roles/", RoleListView.as_view(), name="role_list"),
    path("users-lite/", UserLiteListView.as_view(), name="user_lite"),
    path("roles-lite/", RoleLiteListView.as_view(), name="role_lite"),
]
