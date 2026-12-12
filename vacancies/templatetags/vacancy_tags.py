from django import template
from django.contrib.humanize.templatetags.humanize import intcomma
from vacancies.skills import SKILLS

register = template.Library()


@register.filter
def skill_name(value):
    return SKILLS.get(value, value)


@register.filter
def salary(vacancy):
    low, high = vacancy.salary_from, vacancy.salary_to
    currency = {"RUR": "₽", "RUB": "₽", "USD": "$", "EUR": "€", "BYR": "BYN"}.get(
        vacancy.salary_currency, vacancy.salary_currency,
    )
    if low and high:
        return f"{intcomma(low)} – {intcomma(high)} {currency}"
    if low:
        return f"от {intcomma(low)} {currency}"
    if high:
        return f"до {intcomma(high)} {currency}"
    return "Зарплата не указана"
