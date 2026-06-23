from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import Role, User, UserRole


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = UserSerializer(self.user).data
        return data


class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = ["id", "name", "description", "is_builtin", "is_active", "permissions"]

    def get_permissions(self, obj):
        from .models import ROLE_PERMISSIONS
        return ROLE_PERMISSIONS.get(obj.name, [])


class UserSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    responsible_party_name = serializers.CharField(
        source="responsible_party.name", read_only=True, default=None
    )

    class Meta:
        model = User
        fields = [
            "id", "username", "email", "first_name", "last_name", "full_name_th",
            "department", "position", "is_active", "is_superuser", "roles", "permissions",
            "responsible_party", "responsible_party_name",
        ]

    def get_roles(self, obj):
        return obj.role_names()

    def get_permissions(self, obj):
        return sorted(obj.get_permission_codes())


class UserRoleUpdateSerializer(serializers.Serializer):
    roles = serializers.ListField(child=serializers.UUIDField(), allow_empty=True)

    def update(self, user, validated_data):
        request = self.context.get("request")
        actor = getattr(request, "user", None)
        UserRole.objects.filter(user=user).delete()
        for role_id in validated_data["roles"]:
            UserRole.objects.create(user=user, role_id=role_id, assigned_by=actor)
        return user
