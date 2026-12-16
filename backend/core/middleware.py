from django.http import JsonResponse

from accounts.api_exception_handler import error_body


def csrf_failure(request, reason=""):
    return JsonResponse(error_body({"detail": "Проверка CSRF не пройдена"}, "permission_denied"), status=403)


class ApiResponseMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/v1/"):
            if response.status_code >= 400 and not response.get("Content-Type", "").startswith("application/json"):
                response = JsonResponse(
                    error_body(
                        {"detail": "Ресурс недоступен" if response.status_code < 500 else "Ошибка сервера"},
                        "not_found" if response.status_code == 404 else "server_error",
                    ),
                    status=response.status_code,
                )
            response["Cache-Control"] = "private, no-store"
            response["X-Content-Type-Options"] = "nosniff"
        return response
