from django import template
from django.contrib.humanize.templatetags.humanize import intcomma

register = template.Library()
SKILLS = {"java": "Java", "react": "React", "fullstack": "Fullstack", "spring": "Spring",
          "sql": "SQL", "postgresql": "PostgreSQL", "kafka": "Kafka", "docker": "Docker",
          "kubernetes": "Kubernetes", "cicd": "CI/CD", "testing": "Тестирование", "git": "Git",
          "architecture": "Архитектура", "javascript": "JavaScript", "typescript": "TypeScript",
          "css": "HTML / CSS", "nextjs": "Next.js", "redux": "Redux", "vue": "Vue", "nuxt": "Nuxt",
          "angular": "Angular", "nodejs": "Node.js", "nestjs": "NestJS / Express", "python": "Python",
          "django": "Django / FastAPI", "go": "Go", "php": "PHP", "laravel": "Laravel / Symfony",
          "csharp": "C# / .NET", "mysql": "MySQL", "mongodb": "MongoDB", "redis": "Redis", "graphql": "GraphQL / REST"}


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
