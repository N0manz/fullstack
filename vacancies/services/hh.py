"""Python port of the colleague's HH JSON-shard scraper.

Same search expressions, page limits, six workers and grade/skill inference.
Network and parsing failures remain visible instead of masquerading as a full run.
"""
import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from .queries import QUERIES
from vacancies.companies import COMPANIES, classify_company, employer_id_for_key
from vacancies.directions import DIRECTION_NAMES, EXTRA_BASE_QUERIES, EXTRA_SKILL_QUERIES
from vacancies.skills import SKILLS

SEARCH_URL = "https://hh.ru/shards/vacancy/search"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)
BASE_QUERIES = (*QUERIES[:3], *EXTRA_BASE_QUERIES)
# Cover every direction first, before more specific skill searches consume the time budget.
ALL_QUERIES = (*BASE_QUERIES, *QUERIES[3:], *EXTRA_SKILL_QUERIES)


def company_queries(queries):
    """Employer profiles use skill search: a department's job title need not name its stack."""
    original_bases = {direction: expression for direction, _, expression, _ in QUERIES[:3]}
    bases = {"java": "(Java NOT JavaScript)", "react": "(React)", "fullstack": original_bases["fullstack"]}
    return [(direction, skill,
             bases[direction] + expression[len(original_bases[direction]):]
             if direction in original_bases and expression.startswith(original_bases[direction]) else expression, limit)
            for direction, skill, expression, limit in queries]


class HhError(Exception):
    pass


def text(value, fallback=""):
    return html.unescape(re.sub(r"<[^>]*>", "", value)).strip() if isinstance(value, str) and value.strip() else fallback


def infer_grade(title, experience):
    lower = title.lower()
    groups = (
        ("lead", ("lead", "тимлид", "руководител", "архитектор", "architect", "principal", "head of")),
        ("senior", ("senior", "сеньор", "синьор", "старший", "ведущий", "главный", "sr.")),
        ("junior", ("junior", "джун", "младший", "стажер", "стажёр", "intern", "trainee")),
        ("middle", ("middle", "мидл", "миддл")),
    )
    for grade, markers in groups:
        if any(marker in lower for marker in markers):
            return grade
    return {"noExperience": "junior", "between1And3": "middle",
            "between3And6": "senior", "moreThan6": "lead"}.get(experience, "middle")


def contains_token(value, token):
    # Same letter/digit boundaries as Character.isLetterOrDigit in the Java parser.
    return bool(re.search(r"(?<![^\W_])" + re.escape(token) + r"(?![^\W_])", value))


def infer_skills(title, snippet, direction):
    value = (title + " " + snippet).lower()
    skills = {direction} if direction in SKILLS else set()
    substring_rules = {"docker": ("docker",), "kubernetes": ("k8s", "kubernetes")}
    token_rules = {}
    if direction in ("react", "fullstack"):
        substring_rules.update({"react": ("react",), "typescript": ("typescript",),
                                "javascript": ("javascript",), "nextjs": ("next.js", "nextjs"),
                                "redux": ("redux",)})
        token_rules.update({"typescript": "ts", "javascript": "js"})
    if direction in ("java", "fullstack"):
        substring_rules.update({"spring": ("spring",), "kafka": ("kafka",), "postgresql": ("postgres",)})
        token_rules["java"] = "java"
    if direction == "fullstack":
        substring_rules.update({
            "vue": ("vue.js", "vuejs"), "nuxt": ("nuxt",), "angular": ("angular",),
            "nodejs": ("node.js", "nodejs"), "nestjs": ("nestjs", "nest.js", "express"),
            "python": ("python",), "django": ("django", "fastapi", "flask"),
            "go": ("golang",), "laravel": ("laravel", "symfony"),
            "csharp": ("c#", ".net", "asp.net"), "mysql": ("mysql", "mariadb"),
            "mongodb": ("mongodb",), "redis": ("redis",), "graphql": ("graphql",),
        })
        token_rules.update({"vue": "vue", "nodejs": "node", "go": "go", "php": "php", "mongodb": "mongo"})
    skills.update(skill for skill, needles in substring_rules.items() if any(needle in value for needle in needles))
    skills.update(skill for skill, token in token_rules.items() if contains_token(value, token))
    # Apply shared technology recognition to all directions, including sparse shard titles.
    common_tokens = {key: key for key in (
        "python", "java", "react", "sql", "git", "php", "go", "kafka", "redis", "mysql",
        "kotlin", "swift", "linux", "terraform", "ansible", "selenium", "playwright", "pytest",
        "pandas", "numpy", "pytorch", "tensorflow", "spark", "airflow", "tableau", "figma",
        "javascript", "typescript", "angular", "vue", "docker", "kubernetes", "spring",
    )}
    skills.update(key for key, token in common_tokens.items() if contains_token(value, token))
    phrases = {
        "cpp": ("c++", "с++", "c/c++"), "csharp": ("c#", ".net"),
        "nodejs": ("node.js", "nodejs"), "nestjs": ("nestjs", "nest.js"),
        "django": ("django", "fastapi", "flask"), "laravel": ("laravel", "symfony"),
        "postgresql": ("postgresql", "postgres"), "powerbi": ("power bi", "powerbi"),
        "onec": ("1с", "1c"), "testing": ("тестиров", "тестирован", "sdet"),
        "css": ("css", "html"),
    }
    skills.update(key for key, needles in phrases.items() if any(needle in value for needle in needles))
    if contains_token(value, "qa"):
        skills.add("testing")
    return skills


def parse_published_at(node):
    publication = node.get("publicationTime") or {}
    if not isinstance(publication, dict):
        publication = {"$": publication}
    for value in (publication.get("$"), node.get("creationTime")):
        if isinstance(value, str) and value.strip():
            try:
                result = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if result.tzinfo is not None:
                    return result.astimezone(timezone.utc)
            except ValueError:
                pass
    epoch = publication.get("@timestamp")
    if isinstance(epoch, (int, float)) and not isinstance(epoch, bool) and epoch > 0:
        try:
            return datetime.fromtimestamp(epoch, tz=timezone.utc)
        except (ValueError, OverflowError, OSError):
            pass
    # A fabricated publication date would corrupt period comparisons.
    raise ValueError("Отсутствует корректная дата публикации")


def salary_amount(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 10**15:
        return round(value)
    return None


@dataclass
class ScrapedVacancy:
    external_id: str
    title: str
    company: str
    city: str
    grade: str
    published_at: datetime
    url: str
    salary_from: int | None
    salary_to: int | None
    salary_currency: str
    salary_gross: bool | None
    directions: set = field(default_factory=set)
    skills: set = field(default_factory=set)
    hh_employer_id: str = ""


def parse_vacancy(node, direction, skill):
    raw_id = node.get("vacancyId")
    if isinstance(raw_id, bool) or not str(raw_id).isdigit() or int(raw_id) <= 0:
        raise ValueError("Отсутствует ID вакансии")
    external_id = str(raw_id)
    title = text(node.get("name"), "Разработчик")
    company = node.get("company") or {}
    compensation = node.get("compensation") or {}
    snippet = node.get("snippet") or {}
    experience = node.get("workExperience", "")
    if isinstance(experience, dict):
        experience = experience.get("id", "")
    url = (node.get("links") or {}).get("desktop", "")
    parsed = urlsplit(url) if isinstance(url, str) else None
    # Only direct HH links are exposed to users, never arbitrary scraped schemes.
    if not parsed or parsed.scheme != "https" or not (parsed.hostname == "hh.ru" or (parsed.hostname or "").endswith(".hh.ru")):
        url = f"https://hh.ru/vacancy/{external_id}"
    skills = infer_skills(title, text(snippet.get("requirement")) + " " + text(snippet.get("responsibility")), direction)
    if skill in SKILLS:
        skills.add(skill)
    gross = compensation.get("gross")
    employer_id = company.get("id", company.get("employerId", company.get("companyId", "")))
    employer_id = str(employer_id) if not isinstance(employer_id, bool) and str(employer_id).isdigit() else ""
    return ScrapedVacancy(
        external_id=external_id, title=title[:500],
        company=text(company.get("visibleName"), text(company.get("name"), "Компания"))[:300],
        city=text((node.get("area") or {}).get("name"), "Не указан")[:250],
        grade=infer_grade(title, experience), published_at=parse_published_at(node), url=url[:500],
        salary_from=salary_amount(compensation.get("from")), salary_to=salary_amount(compensation.get("to")),
        salary_currency=text(compensation.get("currencyCode"), "RUR").upper()[:10],
        salary_gross=gross if isinstance(gross, bool) else None,
        directions={direction}, skills=skills,
        hh_employer_id=employer_id[:32],
    )


@dataclass
class FetchResult:
    vacancies: list[ScrapedVacancy] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    successful_pages: int = 0


class HhVacancyScraper:
    def __init__(self, *, workers=6, timeout=15, max_seconds=150, max_pages=None, directions=None, companies=None,
                 base_only=False):
        if directions and set(directions) - DIRECTION_NAMES.keys():
            raise ValueError("Неизвестное направление для сбора.")
        self.workers = workers
        self.timeout = timeout
        self.max_seconds = max_seconds
        self.max_pages = max_pages
        self.queries = [q for q in (BASE_QUERIES if base_only else ALL_QUERIES) if not directions or q[0] in directions]
        self.employer_ids = tuple(dict.fromkeys(employer_id_for_key(key) for key in companies or []))
        if self.employer_ids:
            self.queries = company_queries(self.queries)

    def fetch_page(self, query, page, deadline, employer_id=None):
        parameters = {
            "text": query, "items_on_page": 100, "page": page, "order_by": "publication_time",
        }
        if employer_id:
            parameters["employer_id"] = employer_id
        url = SEARCH_URL + "?" + urlencode(parameters)
        request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                                        "X-Requested-With": "XMLHttpRequest"})
        for attempt in range(2):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise HhError("Превышено время сбора")
            try:
                with urlopen(request, timeout=min(self.timeout, remaining)) as response:
                    root = json.load(response)
                items = root.get("vacancySearchResult", {}).get("vacancies")
                if not isinstance(items, list):
                    raise HhError("hh.ru вернул неожиданный JSON (возможно, проверку доступа)")
                return items
            except HTTPError as exc:
                if attempt == 0 and (exc.code == 429 or 500 <= exc.code < 600):
                    time.sleep(min(1, max(0, deadline - time.monotonic())))
                    continue
                raise HhError(f"hh.ru ответил HTTP {exc.code}") from exc
            except (URLError, TimeoutError, OSError) as exc:
                raise HhError("Не удалось подключиться к hh.ru") from exc
            except (ValueError, AttributeError) as exc:
                raise HhError("hh.ru вернул некорректный JSON") from exc
        raise HhError("Не удалось получить ответ hh.ru")

    def run_query(self, query, deadline, employer_id=None):
        direction, skill, expression, page_limit = query
        result = FetchResult()
        for page in range(min(page_limit, self.max_pages or page_limit)):
            try:
                items = self.fetch_page(expression, page, deadline, employer_id=employer_id) if employer_id else self.fetch_page(expression, page, deadline)
            except HhError as exc:
                scope = f"работодатель {employer_id}, " if employer_id else ""
                result.errors.append(f"{scope}{direction}/{skill}, страница {page + 1}: {exc}")
                break
            result.successful_pages += 1
            skipped = 0
            for node in items:
                try:
                    vacancy = parse_vacancy(node, direction, skill)
                    if employer_id:
                        expected_key = next((key for key, company in COMPANIES.items()
                                             if company.employer_id == employer_id), None)
                        legacy_match = (not vacancy.hh_employer_id and expected_key
                                        and classify_company(vacancy.company) == expected_key)
                        if vacancy.hh_employer_id != employer_id and not legacy_match:
                            raise ValueError("В ответе вакансии другого работодателя")
                    result.vacancies.append(vacancy)
                except (ValueError, TypeError, AttributeError, OverflowError):
                    skipped += 1
            if skipped:
                result.errors.append(f"{direction}/{skill}: пропущено некорректных записей — {skipped}")
            if len(items) < 100:
                break
        return result

    def fetch_all(self):
        deadline = time.monotonic() + self.max_seconds
        merged = {}
        result = FetchResult()
        jobs = [(query, employer_id) for query in self.queries for employer_id in (self.employer_ids or (None,))]
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            # Map keeps original query order, making duplicate selection deterministic.
            for part in pool.map(lambda job: self.run_query(job[0], deadline, job[1]), jobs):
                result.errors.extend(part.errors)
                result.successful_pages += part.successful_pages
                for vacancy in part.vacancies:
                    existing = merged.get(vacancy.external_id)
                    if existing:
                        existing.skills.update(vacancy.skills)
                        existing.directions.update(vacancy.directions)
                        existing.hh_employer_id = existing.hh_employer_id or vacancy.hh_employer_id
                    else:
                        merged[vacancy.external_id] = vacancy
        result.vacancies = sorted(merged.values(), key=lambda v: v.published_at, reverse=True)
        return result
