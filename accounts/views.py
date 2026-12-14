from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from rest_framework.exceptions import (
    AuthenticationFailed,
    PermissionDenied,
    ValidationError,
)
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.models import AuditLog
from departments.models import Department

from . import tokens
from .limits import check_limit
from .models import User
from .permissions import CanInviteStaff
from .serializers import (
    EmailInput,
    LoginInput,
    PasswordInput,
    ProfileInput,
    ProfileSerializer,
    StaffInput,
    VerifyInput,
)


@method_decorator([never_cache, csrf_protect], name="dispatch")
class AccountView(APIView):
    parser_classes = (JSONParser,)


class PublicView(AccountView):
    permission_classes = (AllowAny,)


class CsrfToken(PublicView):
    def get(self, request):
        return Response({"csrfToken": get_token(request)})


def read_input(request, serializer, *, ip_limit=10, email_limit=None):
    check_limit(request, ip_limit)
    form = serializer(data=request.data)
    form.is_valid(raise_exception=True)
    if email_limit:
        check_limit(request, email_limit, email=form.validated_data["email"])
    return form.validated_data


class Register(PublicView):
    def post(self, request):
        email = read_input(request, EmailInput, email_limit=3)["email"]
        if not User.objects.filter(email=email).exists():
            tokens.send_signup(email)
        return Response(status=202)


class VerifyEmail(PublicView):
    def post(self, request):
        data = read_input(request, VerifyInput)
        tokens.verify_email(**data, request_id=request.request_id)
        return Response(status=201)


class Login(PublicView):
    def post(self, request):
        credentials = read_input(request, LoginInput, ip_limit=20, email_limit=5)
        user = authenticate(request, **credentials)
        if user is None:
            raise AuthenticationFailed("Check your email and password.")
        login(request, user)
        return Response(ProfileSerializer(user).data)


class Logout(AccountView):
    def post(self, request):
        logout(request)
        return Response(status=204)


class PasswordReset(PublicView):
    def post(self, request):
        email = read_input(request, EmailInput, email_limit=3)["email"]
        tokens.request_reset(email)
        return Response(status=202)


class ConfirmReset(PublicView):
    def post(self, request):
        data = read_input(request, PasswordInput)
        tokens.reset_password(**data, request_id=request.request_id)
        return Response(status=204)


class Profile(AccountView):
    def get(self, request):
        return Response(ProfileSerializer(request.user).data)

    def patch(self, request):
        changes = read_input(request, ProfileInput, ip_limit=30)
        if not changes:
            raise ValidationError("Provide a name or language.")
        for field, value in changes.items():
            setattr(request.user, field, value)
        request.user.save(update_fields=list(changes))
        return Response(ProfileSerializer(request.user).data)


class InviteStaff(AccountView):
    permission_classes = (CanInviteStaff,)

    def post(self, request):
        data = read_input(request, StaffInput, email_limit=3)
        if User.objects.filter(email=data["email"]).exists():
            raise ValidationError({"email": "This address already has an account."})
        target_id = tokens.send_signup(**data, inviter=request.user)
        AuditLog.objects.create(
            actor=request.user,
            target_id=target_id,
            action="staff_invited",
            request_id=request.request_id,
        )
        return Response(status=202)


class Departments(AccountView):
    def get(self, request):
        user = request.user
        teams = Department.objects.filter(is_active=True)
        if user.role in (User.Role.OFFICER, User.Role.WORKER):
            teams = teams.filter(pk=user.department_id)
        elif user.role not in (User.Role.ADMIN, User.Role.SUPER_ADMIN):
            raise PermissionDenied()
        return Response(list(teams.order_by("name").values("id", "code", "name")))
