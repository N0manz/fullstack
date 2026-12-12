"""JSON transport, bounded input and consistent HTTP errors."""
from functools import wraps
import json
import logging

from django.core.exceptions import PermissionDenied, RequestDataTooBig
from django.core.paginator import EmptyPage, Paginator
from django.http import Http404, JsonResponse, QueryDict
from django.views.csrf import csrf_failure as html_csrf_failure

logger = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status, code, message, fields=None):
        self.status, self.code, self.message, self.fields = status, code, message, fields


def error_response(status, code, message, fields=None):
    error = {"code": code, "message": message}
    if fields is not None:
        error["fields"] = fields
    response = JsonResponse({"error": error}, status=status, json_dumps_params={"ensure_ascii": False})
    response["Cache-Control"] = "no-store"
    if status == 401:
        response["WWW-Authenticate"] = 'Session realm="api"'
    return response


def api_endpoint(methods, *, public=False):
    allowed = list(dict.fromkeys([*methods, *(["HEAD"] if "GET" in methods else []), "OPTIONS"]))

    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            try:
                if request.method not in allowed:
                    response = error_response(405, "method_not_allowed", "Метод не поддерживается.")
                    response["Allow"] = ", ".join(allowed)
                    return response
                if not public and not request.user.is_authenticated:
                    raise ApiError(401, "not_authenticated", "Войдите в аккаунт.")
                if not request.accepts("application/json"):
                    raise ApiError(406, "not_acceptable", "Ответы API доступны в application/json.")
                response = (JsonResponse({"methods": allowed}) if request.method == "OPTIONS"
                            else view(request, *args, **kwargs))
            except ApiError as exc:
                response = error_response(exc.status, exc.code, exc.message, exc.fields)
            except Http404:
                response = error_response(404, "not_found", "Объект не найден.")
            except PermissionDenied:
                response = error_response(403, "permission_denied", "Недостаточно прав.")
            except RequestDataTooBig:
                response = error_response(413, "payload_too_large", "Слишком большой запрос.")
            except Exception:
                logger.exception("API request failed: %s %s", request.method, request.path)
                response = error_response(500, "internal_error", "Не удалось обработать запрос.")
            response["Cache-Control"] = "no-store"
            return response

        wrapped.api_methods = allowed
        return wrapped
    return decorate


def csrf_failure(request, reason=""):
    if request.path.startswith("/api/"):
        return error_response(403, "csrf_failed", "Получите CSRF-токен и передайте его в X-CSRFToken.")
    return html_csrf_failure(request, reason=reason)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ApiError(400, "invalid_body", "Поля JSON не должны повторяться.")
        result[key] = value
    return result


def parse_data(request, *, allowed, required=()):
    body = request.body
    if len(body) > 16_384:
        raise ApiError(413, "payload_too_large", "Лимит тела запроса — 16 КБ.")
    try:
        if request.content_type == "application/json":
            data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
        elif request.content_type == "application/x-www-form-urlencoded":
            query = QueryDict(body, encoding="utf-8")
            if any(len(values) != 1 for key, values in query.lists()):
                raise ApiError(400, "invalid_body", "Поля формы не должны повторяться.")
            data = query.dict()
            data.pop("csrfmiddlewaretoken", None)
        else:
            raise ApiError(415, "unsupported_media_type", "Используйте JSON или URL-encoded форму.")
    except (ValueError, UnicodeDecodeError):
        raise ApiError(400, "invalid_body", "Некорректный JSON или кодировка UTF-8.") from None
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_body", "Ожидается объект с полями.")
    if set(data) - set(allowed):
        raise ApiError(400, "unknown_fields", "В запросе есть неизвестные или недоступные для записи поля.")
    if set(required) - set(data):
        raise ApiError(400, "missing_fields", "Заполните обязательные поля.",
                       {key: ["Обязательное поле."] for key in required if key not in data})
    if any(not isinstance(value, str) for value in data.values()):
        raise ApiError(400, "invalid_body", "Значения полей должны быть строками.")
    return data


def validate_filters(form_class, request):
    form = form_class(request.GET)
    unknown = set(request.GET) - set(form.fields) - {"page", "page_size"}
    if unknown or any(len(values) != 1 for key, values in request.GET.lists()):
        raise ApiError(400, "invalid_filters", "Неизвестный или повторяющийся параметр фильтра.")
    if not form.is_valid():
        raise ApiError(400, "validation_error", "Исправьте фильтры.", dict(form.errors))
    return form.cleaned_data


def paginate(request, queryset, serialize, *, default_page_size=12):
    try:
        number = int(request.GET.get("page", "1"))
        page_size = int(request.GET.get("page_size", str(default_page_size)))
        if number < 1 or not 1 <= page_size <= 100:
            raise ValueError
    except ValueError:
        raise ApiError(400, "invalid_page", "page должен быть положительным, page_size — от 1 до 100.") from None
    paginator = Paginator(queryset, page_size)
    try:
        page = paginator.page(number)
    except EmptyPage:
        raise Http404 from None

    def link(number):
        params = request.GET.copy()
        params["page"] = number
        return f"{request.path}?{params.urlencode()}"

    return JsonResponse({
        "count": paginator.count, "page": page.number, "page_size": page_size,
        "total_pages": paginator.num_pages,
        "next": link(page.next_page_number()) if page.has_next() else None,
        "previous": link(page.previous_page_number()) if page.has_previous() else None,
        "results": [serialize(item) for item in page.object_list],
    }, json_dumps_params={"ensure_ascii": False})
