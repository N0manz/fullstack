"""Search catalogue, not a claim about a market-wide ranking. Rankings use saved data."""
DIRECTION_NAMES = {
    "java": "Java", "react": "React", "fullstack": "Fullstack",
    "python": "Python", "frontend": "Frontend", "nodejs": "Node.js",
    "go": "Go", "csharp": "C# / .NET", "php": "PHP", "cpp": "C / C++",
    "qa": "Тестирование / QA", "devops": "DevOps / SRE",
    "data_analytics": "Аналитика данных / BI", "data_science": "Data Science / ML",
    "android": "Android", "ios": "iOS", "onec": "1С",
    "system_analysis": "Системная аналитика", "security": "Информационная безопасность",
    "design": "UX / UI дизайн",
}

# Title searches avoid treating every job that merely mentions a language as that role.
EXTRA_SEARCHES = {
    "python": "NAME:(Python)",
    "frontend": 'NAME:(Frontend OR Фронтенд OR "Front-end" OR "Front end")',
    "nodejs": 'NAME:("Node.js" OR NodeJS OR NestJS OR "Node developer" OR "Node-разработчик")',
    "go": 'NAME:(Golang OR (Go AND (Developer OR Engineer OR Разработчик OR Программист OR Backend)))',
    "csharp": 'NAME:("C#" OR ".NET" OR "C Sharp" OR "ASP.NET")',
    "php": "NAME:(PHP OR Laravel OR Symfony)",
    "cpp": 'NAME:("C++" OR "С++" OR "C/C++" OR "C developer" OR "C-разработчик")',
    "qa": 'NAME:(QA OR Тестировщик OR Тестировщица OR "Quality Assurance" OR "Инженер по тестированию" OR SDET)',
    "devops": 'NAME:(DevOps OR SRE OR "Platform Engineer" OR "Инженер инфраструктуры")',
    "data_analytics": 'NAME:("Аналитик данных" OR "Data Analyst" OR "BI-аналитик" OR "BI Analyst" OR "Продуктовый аналитик")',
    "data_science": 'NAME:("Data Scientist" OR "Machine Learning" OR "ML Engineer" OR "ML-инженер" OR "Data Science")',
    "android": "NAME:(Android)",
    "ios": 'NAME:(iOS OR "iPhone developer" OR "Swift developer" OR "Swift-разработчик")',
    "onec": 'NAME:("1С" OR "1C") AND NAME:(Разработчик OR Программист OR Developer)',
    "system_analysis": 'NAME:("Системный аналитик" OR "System Analyst" OR "Systems Analyst")',
    "security": 'NAME:("Информационная безопасность" OR "Инженер ИБ" OR "Application Security" OR "Security Engineer" OR SOC OR Пентестер)',
    "design": 'NAME:(UX OR UI OR "UX/UI" OR "Продуктовый дизайнер")',
}

# The shard does not always return snippets; skill subqueries supply explicit search evidence.
SEARCH_SKILLS = {
    "python": ("django", "sql", "docker", "pytest"),
    "frontend": ("typescript", "react", "vue", "angular"),
    "nodejs": ("typescript", "nestjs", "postgresql", "docker"),
    "go": ("postgresql", "kafka", "docker", "kubernetes"),
    "csharp": ("sql", "postgresql", "docker"),
    "php": ("laravel", "mysql", "docker"), "cpp": ("linux", "git", "testing"),
    "qa": ("python", "java", "selenium", "playwright", "sql"),
    "devops": ("linux", "docker", "kubernetes", "terraform", "ansible"),
    "data_analytics": ("sql", "python", "powerbi", "tableau"),
    "data_science": ("python", "pandas", "pytorch", "tensorflow", "spark"),
    "android": ("kotlin", "java", "testing"), "ios": ("swift", "testing"),
    "onec": ("sql", "git"), "system_analysis": ("sql", "graphql", "architecture"),
    "security": ("linux", "python"), "design": ("figma", "css"),
}
SKILL_SEARCH_TERMS = {
    "django": "Django OR FastAPI OR Flask", "testing": "Тестирование OR Testing OR Tests OR Тесты",
    "nestjs": "NestJS OR Express OR Fastify", "laravel": "Laravel OR Symfony",
    "kubernetes": "Kubernetes OR k8s", "postgresql": "PostgreSQL OR Postgres",
    "powerbi": '"Power BI" OR PowerBI', "graphql": "GraphQL OR REST",
    "architecture": 'Архитектура OR Architecture OR "System Design"',
}
EXTRA_BASE_QUERIES = tuple((key, "", expression, 5) for key, expression in EXTRA_SEARCHES.items())
EXTRA_SKILL_QUERIES = tuple(
    (key, skill, f"({EXTRA_SEARCHES[key]}) AND ({SKILL_SEARCH_TERMS.get(skill, skill)})", 2)
    for key, skills in SEARCH_SKILLS.items() for skill in skills
)
