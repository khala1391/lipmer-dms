from django.urls import path

from .views import ChangePasswordView, CustomTokenObtainPairView, MeView

urlpatterns = [
    path("", CustomTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("me/", MeView.as_view(), name="me"),
    path("change-password/", ChangePasswordView.as_view(), name="change_password"),
]
