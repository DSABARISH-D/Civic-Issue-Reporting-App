from django.urls import path

from . import views

urlpatterns = [
    path("auth/csrf/", views.CsrfToken.as_view(), name="csrf"),
    path("auth/register/", views.Register.as_view(), name="register"),
    path("auth/verify-email/", views.VerifyEmail.as_view(), name="verify-email"),
    path("auth/login/", views.Login.as_view(), name="login"),
    path("auth/logout/", views.Logout.as_view(), name="logout"),
    path("auth/password-reset/", views.PasswordReset.as_view(), name="password-reset"),
    path(
        "auth/password-reset/confirm/",
        views.ConfirmReset.as_view(),
        name="confirm-reset",
    ),
    path("profile/", views.Profile.as_view(), name="profile"),
    path("staff/", views.InviteStaff.as_view(), name="invite-staff"),
    path("departments/", views.Departments.as_view(), name="departments"),
]
