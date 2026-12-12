"""Tracked HH employer profiles and aliases for records saved before employer IDs."""
from dataclasses import dataclass
from collections import defaultdict
from hashlib import sha256
import re
import unicodedata


@dataclass(frozen=True)
class Company:
    key: str
    name: str
    employer_id: str
    aliases: tuple[str, ...]
    vacancy_count: int = 0

    @property
    def url(self):
        return f"https://hh.ru/employer/{self.employer_id}" if self.employer_id else ""


# Public HH employer profiles, checked 27.11.2026. Departments share the employer ID.
COMPANIES = {
    company.key: company for company in (
        Company("yandex", "Яндекс", "1740", ("яндекс", "yandex")),
        Company("sber", "Сбер", "3529", ("сбер", "сбербанк", "sber", "sberbank")),
        Company("tbank", "Т-Банк", "78638", ("т банк", "t bank", "тинькофф", "tinkoff")),
        Company("alfabank", "Альфа-Банк", "80", ("альфа банк", "альфабанк", "alfa bank", "alfabank")),
    )
}
COMPANY_CHOICES = [(key, company.name) for key, company in COMPANIES.items()]


def normalize_company(name):
    normalized = " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", name or "").casefold().replace("ё", "е")))
    words = normalized.split()
    while words and words[0] in {"ооо", "ао", "пао", "зао", "оао"}:
        words.pop(0)
    return " ".join(words)


def classify_company(name, employer_id=""):
    """Prefer HH's identifier; legacy fallback matches whole brand names, including IT departments."""
    if employer_id:
        return next((key for key, company in COMPANIES.items() if company.employer_id == str(employer_id)), "")
    normalized = normalize_company(name)
    for key, company in COMPANIES.items():
        if any(normalized == alias or normalized.startswith(alias + " ") for alias in company.aliases):
            return key
    return ""


def company_identity(name, employer_id=""):
    """Keep four existing URLs; every other employer gets a stable identity as well."""
    known = classify_company(name, employer_id)
    if known:
        return known
    if employer_id and str(employer_id).isdigit():
        return f"hh-{employer_id}"
    normalized = normalize_company(name)
    if normalized in {"", "компания", "не указан", "не указана"}:
        return ""
    return "name-" + sha256(normalized.encode()).hexdigest()[:24]


def company_name(key, fallback):
    return COMPANIES[key].name if key in COMPANIES else fallback


def employer_id_for_key(key):
    if key in COMPANIES:
        return COMPANIES[key].employer_id
    if key.startswith("hh-") and key[3:].isdigit() and len(key[3:]) <= 32:
        return key[3:]
    raise ValueError("Для адресного сбора нужен ID работодателя hh.ru.")


def company_catalog():
    """All saved employers, ordered by unique vacancy count; queried only at request time."""
    from django.db.models import Count
    from .models import Vacancy

    grouped = Vacancy.objects.exclude(company_key="").order_by().values(
        "company_key", "company", "hh_employer_id",
    ).annotate(total=Count("pk")).order_by("-total", "company", "hh_employer_id")
    catalog, counts = dict(COMPANIES), defaultdict(int)
    for row in grouped:
        key = row["company_key"]
        counts[key] += row["total"]
        if key not in catalog:
            employer_id = row["hh_employer_id"] or (key[3:] if key.startswith("hh-") else "")
            catalog[key] = Company(key, row["company"], employer_id, ())
    result = [Company(c.key, c.name, c.employer_id, c.aliases, counts[c.key]) for c in catalog.values()]
    return {c.key: c for c in sorted(result, key=lambda c: (-c.vacancy_count, c.name.casefold(), c.key))}


def reconcile_company_identities():
    """Attach legacy names only if exactly one HH ID was observed for that normalized name."""
    from .models import Vacancy

    rows = list(Vacancy.objects.only("external_id", "company", "hh_employer_id", "company_key"))
    ids_by_name = defaultdict(set)
    for row in rows:
        if row.hh_employer_id:
            ids_by_name[normalize_company(row.company)].add(row.hh_employer_id)
    changed = []
    for row in rows:
        candidates = ids_by_name[normalize_company(row.company)]
        employer_id = row.hh_employer_id or (next(iter(candidates)) if len(candidates) == 1 else "")
        key = company_identity(row.company, employer_id)
        if (row.hh_employer_id, row.company_key) != (employer_id, key):
            row.hh_employer_id, row.company_key = employer_id, key
            changed.append(row)
    Vacancy.objects.bulk_update(changed, ["hh_employer_id", "company_key"], batch_size=500)
    return len(changed)
