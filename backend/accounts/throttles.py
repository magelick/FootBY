from rest_framework.throttling import AnonRateThrottle


class BurstAnonThrottle(AnonRateThrottle):
    scope = "anon_burst"


class SensitiveThrottle(AnonRateThrottle):
    scope = "auth_sensitive"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}
