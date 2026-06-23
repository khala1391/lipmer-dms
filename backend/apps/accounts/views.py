from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework_simplejwt.views import TokenObtainPairView

from .models import Role, User
from .serializers import (
    CustomTokenObtainPairSerializer,
    RoleSerializer,
    UserRoleUpdateSerializer,
    UserSerializer,
)


class CustomTokenObtainPairView(TokenObtainPairView):
    permission_classes = [AllowAny]
    serializer_class = CustomTokenObtainPairSerializer


class MeView(generics.RetrieveAPIView):
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class ChangePasswordView(generics.GenericAPIView):
    def post(self, request):
        user = request.user
        if not user.check_password(request.data.get("old_password", "")):
            return Response({"old_password": ["Wrong password."]}, status=400)
        new_password = request.data.get("new_password", "")
        if len(new_password) < 8:
            return Response({"new_password": ["Must be at least 8 characters."]}, status=400)
        user.set_password(new_password)
        user.save()
        return Response({"detail": "Password changed successfully."})


class UserListView(generics.ListCreateAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = UserSerializer
    queryset = User.objects.prefetch_related("roles").order_by("username")
    pagination_class = None

    def create(self, request, *args, **kwargs):
        data = request.data
        if not data.get("password"):
            return Response({"password": ["This field is required."]}, status=400)
        user = User(
            username=data.get("username", ""),
            email=data.get("email", ""),
            first_name=data.get("first_name", ""),
            last_name=data.get("last_name", ""),
            full_name_th=data.get("full_name_th", ""),
            department=data.get("department", ""),
            position=data.get("position", ""),
        )
        user.set_password(data["password"])
        user.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = UserSerializer
    queryset = User.objects.all()

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        if user == request.user:
            return Response({"detail": "You cannot delete your own account."}, status=400)
        return super().destroy(request, *args, **kwargs)


class UserRoleUpdateView(generics.UpdateAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = UserRoleUpdateSerializer
    queryset = User.objects.all()

    def update(self, request, *args, **kwargs):
        user = self.get_object()
        serializer = self.get_serializer(user, data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.update(user, serializer.validated_data)
        return Response(UserSerializer(user).data)


class RoleListView(generics.ListAPIView):
    permission_classes = [IsAdminUser]
    serializer_class = RoleSerializer
    queryset = Role.objects.filter(is_active=True)
    pagination_class = None


class AdminResetPasswordView(generics.GenericAPIView):
    """Admin: reset a user's password back to its seeded default."""
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        from .defaults import DEFAULT_PASSWORDS
        try:
            target = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({"detail": "User not found."}, status=404)
        default_pw = DEFAULT_PASSWORDS.get(target.username)
        if not default_pw:
            return Response(
                {"detail": f"No default password defined for '{target.username}'."}, status=400
            )
        target.set_password(default_pw)
        target.save()
        return Response({
            "detail": f"Password for {target.username} reset to default.",
            "username": target.username,
            "password": default_pw,
        })


class UserLiteListView(generics.ListAPIView):
    """Authenticated users can read a minimal user list (for picking approvers/reviewers)."""
    serializer_class = UserSerializer
    queryset = User.objects.filter(is_active=True).prefetch_related("roles").order_by("username")
    pagination_class = None


class RoleLiteListView(generics.ListAPIView):
    """Authenticated users can read roles (for ACL grant forms)."""
    serializer_class = RoleSerializer
    queryset = Role.objects.filter(is_active=True)
    pagination_class = None
