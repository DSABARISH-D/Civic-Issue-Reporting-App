from uuid import UUID, uuid4

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.core.exceptions import ValidationError as PasswordError
from django.core.mail import send_mail
from django.db import transaction
from rest_framework.exceptions import ValidationError

from audit.models import AuditLog
from departments.models import Department

from .models import User
from .permissions import can_invite

SIGNUP_SALT = "accounts.signup"


def invalid_token():
    return ValidationError({"token": ["This code is invalid or has expired."]})


def set_password(user, password):
    if not password.strip():
        raise ValidationError({"password": ["Enter a password."]})
    try:
        validate_password(password, user)
    except PasswordError as exc:
        raise ValidationError({"password": exc.messages}) from exc
    user.set_password(password)


def send_code(email, subject, token):
    send_mail(
        subject,
        f"Use this code in CivicConnect. If you did not request it, ignore this message.\n\n{token}",
        settings.DEFAULT_FROM_EMAIL,
        [email],
    )


def send_signup(email, *, role=User.Role.CITIZEN, department=None, inviter=None):
    details = {
        "id": str(uuid4()),
        "email": email,
        "role": role,
        "department": department.pk.hex if department else None,
        "inviter": inviter.pk.hex if inviter else None,
    }
    token = signing.dumps(details, salt=SIGNUP_SALT)
    send_code(email, "Verify your CivicConnect email", token)
    return details["id"]


@transaction.atomic
def verify_email(token, password, request_id, **profile):
    try:
        details = signing.loads(
            token, salt=SIGNUP_SALT, max_age=settings.SIGNUP_TIMEOUT
        )
    except signing.BadSignature as exc:
        raise invalid_token() from exc

    inviter = None
    if details["inviter"]:
        inviter = User.objects.select_for_update().filter(pk=details["inviter"]).first()
        if inviter is None or not can_invite(inviter):
            raise invalid_token()
    if details["department"]:
        teams = Department.objects.select_for_update().filter(is_active=True)
        if not teams.filter(pk=details["department"]).exists():
            raise invalid_token()

    fields = {
        "id": UUID(details["id"]),
        "role": details["role"],
        "department_id": details["department"],
        **profile,
    }
    candidate = User(email=details["email"], **fields)
    set_password(candidate, password)
    # The unique email also handles two simultaneous uses of the same code.
    user, created = User.objects.get_or_create(
        email=candidate.email, defaults={**fields, "password": candidate.password}
    )
    if not created:
        raise invalid_token()
    if inviter:
        AuditLog.objects.create(
            actor=inviter,
            action="staff_activated",
            target_id=user.pk,
            request_id=request_id,
        )


def request_reset(email):
    user = User.objects.filter(email=email, is_active=True).first()
    if user and user.has_usable_password():
        token = f"{user.pk.hex}:{default_token_generator.make_token(user)}"
        send_code(email, "Reset your CivicConnect password", token)


@transaction.atomic
def reset_password(token, password, request_id):
    try:
        uid, code = token.split(":", 1)
        user = User.objects.select_for_update().get(pk=UUID(uid), is_active=True)
    except (ValueError, User.DoesNotExist) as exc:
        raise invalid_token() from exc

    if not user.has_usable_password() or not default_token_generator.check_token(
        user, code
    ):
        raise invalid_token()
    set_password(user, password)
    user.save(update_fields=["password"])
    AuditLog.objects.create(
        actor=user, target_id=user.pk, action="password_reset", request_id=request_id
    )
