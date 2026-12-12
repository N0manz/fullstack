"""The parser's skill identifiers and the original dashboard stack groups."""

SKILLS = {
    "java": "Java", "react": "React", "fullstack": "Fullstack", "spring": "Spring",
    "sql": "SQL", "postgresql": "PostgreSQL", "kafka": "Kafka", "docker": "Docker",
    "kubernetes": "Kubernetes", "cicd": "CI/CD", "testing": "Тестирование", "git": "Git",
    "architecture": "Архитектура", "javascript": "JavaScript", "typescript": "TypeScript",
    "css": "HTML / CSS", "nextjs": "Next.js", "redux": "Redux", "vue": "Vue", "nuxt": "Nuxt",
    "angular": "Angular", "nodejs": "Node.js", "nestjs": "NestJS / Express", "python": "Python",
    "django": "Django / FastAPI", "go": "Go", "php": "PHP", "laravel": "Laravel / Symfony",
    "csharp": "C# / .NET", "mysql": "MySQL", "mongodb": "MongoDB", "redis": "Redis",
    "graphql": "GraphQL / REST",
    "cpp": "C / C++", "linux": "Linux", "terraform": "Terraform", "ansible": "Ansible",
    "selenium": "Selenium", "playwright": "Playwright", "pytest": "Pytest",
    "kotlin": "Kotlin", "swift": "Swift", "onec": "1С", "pandas": "Pandas", "numpy": "NumPy",
    "pytorch": "PyTorch", "tensorflow": "TensorFlow", "spark": "Apache Spark",
    "airflow": "Airflow", "powerbi": "Power BI", "tableau": "Tableau", "figma": "Figma",
}
SKILL_CHOICES = sorted(SKILLS.items(), key=lambda item: item[1].casefold())

# Each group counts a vacancy once even when several of its skills match.
FRONTEND = {
    "react": ("React", {"react"}), "vue": ("Vue / Nuxt", {"vue", "nuxt"}),
    "nextjs": ("Next.js", {"nextjs"}), "angular": ("Angular", {"angular"}),
    "typescript": ("TypeScript", {"typescript"}), "javascript": ("JavaScript", {"javascript"}),
}
BACKEND = {
    "nodejs": ("Node.js / NestJS", {"nodejs", "nestjs"}),
    "python": ("Python / Django", {"python", "django"}),
    "java": ("Java / Spring", {"java", "spring"}),
    "php": ("PHP / Laravel", {"php", "laravel"}),
    "go": ("Go", {"go"}), "csharp": ("C# / .NET", {"csharp"}),
}
MATRIX_FRONTEND = {key: FRONTEND[key] for key in ("react", "vue", "nextjs", "angular")}
MATRIX_FRONTEND["ts_js"] = ("JS / TS без фреймворка", {"javascript", "typescript"})
FRONTEND_SKILLS = ("react", "vue", "nuxt", "nextjs", "angular", "typescript", "javascript", "css", "redux")
BACKEND_SKILLS = ("nodejs", "nestjs", "python", "django", "java", "spring", "php", "laravel", "go", "csharp")
INFRA_SKILLS = ("postgresql", "sql", "docker", "git", "redis", "mongodb", "mysql", "cicd", "testing", "graphql", "kafka", "kubernetes", "architecture")
PERIOD_CHOICES = [("day", "День"), ("week", "Неделя"), ("month", "Месяц"), ("year", "Год")]
