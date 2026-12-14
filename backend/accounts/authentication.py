from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import CustomUser


class ActiveSessionAuthentication(SessionAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None and result[0].status != CustomUser.Status.ACTIVE:
            raise AuthenticationFailed("Аккаунт неактивен")
        return result
