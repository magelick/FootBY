from rest_framework.views import exception_handler as drf_exception_handler


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    details = response.data
    fields = {}
    if isinstance(details, dict):
        fields = {key: value for key, value in details.items() if key != "detail"}
    response.data = {
        "code": getattr(exc, "default_code", "error"),
        "message": str(details.get("detail", "Ошибка запроса")) if isinstance(details, dict) else "Ошибка запроса",
        "field_errors": fields,
    }
    return response
