from django.urls import path
from django.views.decorators.csrf import csrf_protect

from . import views
from .profile import PhotoView, ProfileView

urlpatterns = [
    path("me/profile", ProfileView.as_view()),
    path("me/photo", PhotoView.as_view()),
    path("auth/resend-verification", csrf_protect(views.ResendVerificationView.as_view())),
    path("auth/csrf", views.CsrfView.as_view()),
    path("auth/register", csrf_protect(views.RegisterView.as_view())),
    path("auth/verify-email", csrf_protect(views.VerifyEmailView.as_view())),
    path("auth/login", csrf_protect(views.LoginView.as_view())),
    path("auth/logout", views.LogoutView.as_view()),
    path("auth/password-reset", csrf_protect(views.PasswordResetView.as_view())),
    path("auth/password-reset/confirm", csrf_protect(views.PasswordResetConfirmView.as_view())),
    path("me", views.MeView.as_view()),
    path("me/roles", views.RolesView.as_view()),
    path("me/role-context", views.RoleContextView.as_view()),
    path("me/email-change", views.EmailChangeView.as_view()),
    path("me/email-change/confirm", views.EmailChangeConfirmView.as_view()),
    path("users/<uuid:user_id>", views.UserDetailView.as_view()),
]
