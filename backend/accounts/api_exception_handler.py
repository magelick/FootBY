from rest_framework.views import exception_handler as drf_exception_handler


def error_body(details, code):
    fields = {}

    def flatten(value, path):
        if isinstance(value, dict):
            for key, child in value.items():
                flatten(child, f"{path}.{key}" if path else str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                flatten(child, f"{path}.{index}" if isinstance(child, (dict, list)) else path)
        else:
            fields.setdefault(path or "non_field_errors", []).append(str(value))

    if isinstance(details, dict):
        for key, value in details.items():
            if key != "detail":
                flatten(value, key)
    else:
        flatten(details, "non_field_errors")
    detail = details.get("detail") if isinstance(details, dict) else None
    if detail is not None and not isinstance(detail, str):
        flatten(detail, "non_field_errors")
        detail = None
    return {"code": code, "message": detail or "Ошибка запроса", "field_errors": fields}


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is not None:
        response.data = error_body(response.data, getattr(exc, "default_code", "error"))
    return response
