from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import CustomUser


class ActiveSessionAuthentication(SessionAuthentication):
    def authenticate(self, request):
        # SessionAuthentication skips anonymous requests; login/register still
        # require CSRF to prevent login CSRF and browser-driven anonymous writes.
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            self.enforce_csrf(request)
        result = super().authenticate(request)
        if result is not None and result[0].status != CustomUser.Status.ACTIVE:
            raise AuthenticationFailed("Аккаунт неактивен")
        return result
