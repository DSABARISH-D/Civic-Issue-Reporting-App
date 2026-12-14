from rest_framework.permissions import BasePermission

from .models import User


def can_invite(user):
    return (
        user.is_authenticated
        and user.is_active
        and user.is_superuser
        and user.role == User.Role.SUPER_ADMIN
    )


class CanInviteStaff(BasePermission):
    def has_permission(self, request, view):
        return can_invite(request.user)
