"""OpenAPI 3.1 contract served by the application, without a separate API service."""
from vacancies.models import Vacancy
from vacancies.skills import SKILL_CHOICES


def build_schema():
    string = {"type": "string"}
    integer = {"type": "integer"}
    nullable_string = {"type": ["string", "null"]}

    def obj(properties, required=()):
        return {"type": "object", "properties": properties, "required": list(required)}

    def ref(name):
        return {"$ref": f"#/components/schemas/{name}"}

    def array(item):
        return {"type": "array", "items": item}

    def page(name):
        return obj({"count": integer, "page": integer, "page_size": integer, "total_pages": integer,
                    "next": nullable_string, "previous": nullable_string, "results": array(ref(name))},
                   ("count", "page", "page_size", "total_pages", "next", "previous", "results"))

    def response(name, status=200):
        return {str(status): {"description": "Успешный ответ", "content": {
            "application/json": {"schema": ref(name)},
        }}}

    def operation(summary, name=None, *, status=200, write=False, public=False, body=None, parameters=()):
        security = {} if public else {"session": []}
        if write:
            security["csrf"] = []
        responses = response(name, status) if name else {str(status): {"description": "Тело ответа отсутствует"}}
        for error in (400, 401, 403, 404, 405, 406, 409, 413, 415, 500):
            responses[str(error)] = {"description": "Ошибка HTTP", "content": {"application/json": {"schema": ref("Error")}}}
        result = {"summary": summary, "security": [security] if security else [], "responses": responses}
        if parameters:
            result["parameters"] = list(parameters)
        if body:
            result["requestBody"] = {"required": True, "content": {
                media: {"schema": ref(body)} for media in ("application/json", "application/x-www-form-urlencoded")
            }}
        return result

    def query(name, schema, description=""):
        return {"name": name, "in": "query", "description": description, "schema": schema}

    pagination = [query("page", {"type": "integer", "minimum": 1, "default": 1}),
                  query("page_size", {"type": "integer", "minimum": 1, "maximum": 100, "default": 12})]
    vacancy_filters = [query(name, string) for name in ("q", "direction", "city", "frontend", "backend")]
    vacancy_filters += [
        query("company", string, "Ключ работодателя из /api/v1/companies/; список компаний формируется из БД"),
        query("grade", {"type": "string", "enum": list(Vacancy.Grade.values)}),
        query("skill", {"type": "string", "enum": [key for key, label in SKILL_CHOICES]}),
        query("available", {"type": "boolean"}, "Без активного плана текущего пользователя"),
        query("period", {"type": "string", "enum": ["day", "week", "month", "year"], "default": "week"}),
        query("sort", {"type": "string", "enum": ["newest", "oldest", "title", "company"]}),
        *[query(key, {"type": "string", "format": "date"}) for key in ("date_from", "date_to")],
    ]
    application_filters = [
        query("q", string), query("date", {"type": "string", "format": "date"}),
        query("status", {"type": "string", "enum": ["active", "cancelled", "completed"]}),
        query("sort", {"type": "string", "enum": ["date", "date_desc", "company", "newest"]}),
    ]
    vacancy = obj({
        **{key: string for key in (
            "id", "title", "company", "company_key", "hh_employer_id", "grade", "city",
            "salary_currency", "source_url", "url", "page_url",
        )},
        "skills": array(string), "directions": array(ref("Direction")),
        "salary_from": {"type": ["integer", "null"]}, "salary_to": {"type": ["integer", "null"]},
        "salary_gross": {"type": ["boolean", "null"]}, "published_at": {"type": "string", "format": "date-time"},
    })
    application = obj({
        "id": integer, **{key: string for key in ("vacancy", "vacancy_title", "company", "note", "url", "page_url")},
        "scheduled_for": {"type": "string", "format": "date"},
        "status": {"type": "string", "enum": ["active", "cancelled", "completed"]},
        **{key: {"type": "string", "format": "date-time"} for key in ("created_at", "updated_at")},
    })
    write_fields = {"vacancy": {"type": "string", "description": "ID сохранённой вакансии hh.ru"},
                    "scheduled_for": {"type": "string", "format": "date"},
                    "note": {"type": "string", "maxLength": 3000, "default": ""}}
    write_schema = {**obj(write_fields, ("vacancy", "scheduled_for")), "additionalProperties": False}
    patch_schema = {**obj(write_fields), "additionalProperties": False}
    paths = {
        "/api/v1/": {"get": operation("Ресурсы API", "Index")},
        "/api/v1/schema/": {"get": operation("Контракт OpenAPI 3.1", "OpenAPI", public=True)},
        "/api/v1/session/": {
            "get": operation("Сессия и CSRF-токен", "Session", public=True),
            "post": operation("Вход по email и паролю", "Session", public=True, write=True, body="Login"),
            "delete": operation("Выход из аккаунта", status=204, public=True, write=True),
        },
        "/api/v1/vacancies/": {"get": operation("Список вакансий", "VacancyPage", parameters=[*vacancy_filters, *pagination])},
        "/api/v1/vacancies/{id}/": {"get": operation("Сохранённая вакансия", "Vacancy")},
        "/api/v1/vacancies/trend/": {"get": operation("Динамика отфильтрованных вакансий", "Trend", parameters=vacancy_filters)},
        "/api/v1/directions/": {"get": operation("Справочник направлений", "Directions")},
        "/api/v1/companies/": {"get": operation("Компании по убыванию числа вакансий", "Companies", parameters=[
            pagination[0], query("page_size", {"type": "integer", "minimum": 1, "maximum": 100, "default": 10}),
        ])},
        "/api/v1/applications/": {
            "get": operation("Собственные планы откликов", "ApplicationPage", parameters=[*application_filters, *pagination]),
            "post": operation("Создать план", "Application", status=201, write=True, body="ApplicationWrite"),
        },
        "/api/v1/applications/{id}/": {
            "get": operation("Собственный план", "Application"),
            "put": operation("Заменить поля активного плана", "Application", write=True, body="ApplicationWrite"),
            "patch": operation("Изменить часть полей активного плана", "Application", write=True, body="ApplicationPatch"),
            "delete": operation("Удалить собственный план без сохранения истории", status=204, write=True),
        },
        "/api/v1/applications/{id}/cancel/": {"post": operation("Отменить план и сохранить историю", "Application", write=True)},
        "/api/v1/applications/{id}/complete/": {"post": operation("Отметить план выполненным", "Application", write=True)},
    }
    for path, methods in paths.items():
        if "{id}" in path:
            methods["parameters"] = [{"name": "id", "in": "path", "required": True,
                                      "schema": integer if "/applications/" in path else string}]
        if "post" in methods and path == "/api/v1/applications/":
            methods["post"]["responses"]["201"]["headers"] = {"Location": {"schema": string}}
    return {
        "openapi": "3.1.0", "info": {"title": "HH Radar API", "version": "1.0.0",
                                     "description": "Сессии и CSRF. Импортированные вакансии доступны только для чтения."},
        "servers": [{"url": "/"}], "paths": paths,
        "components": {
            "securitySchemes": {
                "session": {"type": "apiKey", "in": "cookie", "name": "sessionid"},
                "csrf": {"type": "apiKey", "in": "header", "name": "X-CSRFToken"},
            },
            "schemas": {
                "Index": obj({"version": string, "resources": {"type": "object"}, "documentation": string}),
                "OpenAPI": {"type": "object"}, "Error": obj({"error": obj({
                    "code": string, "message": string, "fields": {"type": "object"},
                }, ("code", "message"))}, ("error",)),
                "Session": obj({"authenticated": {"type": "boolean"}, "csrf_token": string,
                                "user": {"type": ["object", "null"], "properties": {
                                    "id": integer, "email": string, "first_name": string, "is_staff": {"type": "boolean"},
                                }}}),
                "Login": {**obj({"email": {"type": "string", "format": "email"},
                                 "password": {"type": "string", "writeOnly": True}}, ("email", "password")),
                          "additionalProperties": False},
                "Direction": obj({"slug": string, "name": string, "vacancy_count": integer}, ("slug", "name")),
                "Directions": obj({"results": array(ref("Direction"))}, ("results",)),
                "Company": obj({"key": string, "name": string, "hh_employer_id": string,
                                "source_url": string, "vacancy_count": integer}),
                "Companies": page("Company"),
                "Vacancy": vacancy, "VacancyPage": page("Vacancy"),
                "Application": application, "ApplicationPage": page("Application"),
                "ApplicationWrite": write_schema, "ApplicationPatch": patch_schema,
                "Trend": obj({"count": integer, "period": string, "trend": obj({
                    "current": integer, "previous": integer, "percentage": {"type": ["number", "null"]},
                    "state": {"type": "string", "enum": ["up", "down", "flat", "empty", "insufficient"]},
                    **{key: {"type": "string", "format": "date-time"} for key in (
                        "current_start", "current_end", "previous_start", "previous_end",
                        "current_end_exclusive", "previous_end_exclusive",
                    )}, "period_name": string,
                })}),
            },
        },
    }
