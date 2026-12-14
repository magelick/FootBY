from drf_spectacular.extensions import OpenApiAuthenticationExtension


class ActiveSessionScheme(OpenApiAuthenticationExtension):
    target_class = "accounts.authentication.ActiveSessionAuthentication"
    name = "sessionCookie"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "cookie", "name": "sessionid"}
