"""Dashboard business logic. Only saved parser data; no network requests or synthetic history."""
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import ceil, cos, pi, sin
from statistics import median

from django.utils import timezone

from vacancies.models import Vacancy
from vacancies.companies import company_name
from vacancies.skills import (
    BACKEND, BACKEND_SKILLS, FRONTEND, FRONTEND_SKILLS, INFRA_SKILLS, MATRIX_FRONTEND, SKILLS,
)
from .hh import DIRECTION_NAMES
from .trends import period_windows

COLORS = ("#e35430", "#2f73b7", "#228568", "#855ac7", "#b87919", "#bd4779",
          "#087f8c", "#64748b", "#8b5a2b", "#ad4265")
BUCKET_COUNTS = {"day": 30, "week": 12, "month": 12, "year": 3}


def shift_period(start, period, offset):
    if period == "year":
        return start.replace(year=start.year + offset)
    if period == "month":
        index = start.year * 12 + start.month - 1 + offset
        return start.replace(year=index // 12, month=index % 12 + 1)
    return start + timedelta(days=offset * (1 if period == "day" else 7))


def percentage_change(current, previous):
    if not previous:
        return None
    return (Decimal(current - previous) * 100 / previous).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def share(count, total):
    return round(count * 100 / total, 1) if total else None


def matches_stack(skills, key, definitions):
    if not key:
        return True
    if key == "ts_js" and any(skills & MATRIX_FRONTEND[k][1] for k in MATRIX_FRONTEND if k != "ts_js"):
        return False
    return bool(skills & definitions[key][1])


def _counts(items):
    return sum(item["current"] for item in items), sum(item["previous"] for item in items)


def item_stats(items, base):
    current, previous = _counts(items)
    current_total, previous_total = _counts(base)
    current_share, previous_share = share(current, current_total), share(previous, previous_total)
    change_pp = None
    if current_total and previous_total:
        # Subtract unrounded shares; rounding both first can change the answer by 0.1 pp.
        change_pp = float((Decimal(current) * 100 / current_total - Decimal(previous) * 100 / previous_total)
                          .quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    return {
        "count": len(items), "share": share(len(items), len(base)),
        "current": current, "previous": previous, "change": percentage_change(current, previous),
        "current_share": current_share, "previous_share": previous_share,
        "change_pp": change_pp,
        "width": round(len(items) * 100 / len(base)) if base else 0,
    }


def _stack_stats(items, base, definitions):
    result = []
    for key, (label, _) in definitions.items():
        matches = [item for item in items if matches_stack(item["skills"], key, definitions)]
        result.append({"key": key, "label": label, **item_stats(matches, base)})
    return sorted(result, key=lambda row: (-row["count"], row["label"]))


def salary_stats(items):
    """Medians of complete salary ranges, grouped by currency AND tax basis."""
    groups = defaultdict(list)
    for item in items:
        low, high = item["salary_from"], item["salary_to"]
        if low is None or high is None or high < low:
            continue
        currency = "RUB" if item["salary_currency"] in ("RUR", "RUB") else item["salary_currency"]
        groups[(currency, item["salary_gross"])].append((low + high) / 2)
    return [{"currency": key[0], "gross": key[1], "count": len(values),
             "median": round(median(values)), "average": round(sum(values) / len(values))}
            for key, values in sorted(groups.items(), key=lambda pair: (pair[0][0], str(pair[0][1])))]


def line_chart(chart_id, buckets, series, unit="вакансий"):
    """Server-rendered SVG coordinates plus the same data in an accessible table."""
    width, top, bottom = 800, 26, 218
    values = [value for item in series for value in item["values"] if value is not None]
    maximum = 100 if unit == "%" else max(4, ceil(max(values, default=0) / 4) * 4)

    def x(index):
        return 58 + index * width / max(len(buckets) - 1, 1)

    def y(value):
        return bottom - value / maximum * (bottom - top)
    prepared = []
    for index, item in enumerate(series):
        points, segments, segment = [], [], []
        for bucket_index, value in enumerate(item["values"]):
            if value is None:
                if segment:
                    segments.append(" ".join(segment))
                    segment = []
                continue
            px, py = x(bucket_index), y(value)
            segment.append(f"{px:.1f},{py:.1f}")
            points.append({"x": f"{px:.1f}", "y": f"{py:.1f}", "value": value,
                           "label": buckets[bucket_index]["label"],
                           "partial": buckets[bucket_index]["partial"]})
        if segment:
            segments.append(" ".join(segment))
        prepared.append({**item, "color": COLORS[index % len(COLORS)], "points": points, "segments": segments})
    stride = max(1, (len(buckets) + 9) // 10)
    return {
        "id": chart_id, "unit": unit, "series": prepared, "has_data": any(value for value in values),
        "ticks": [{"y": f"{y(maximum * step / 4):.1f}", "value": round(maximum * step / 4, 1)} for step in range(5)],
        "labels": [{"x": f"{x(index):.1f}", **bucket} for index, bucket in enumerate(buckets)
                   if index % stride == 0 or index == len(buckets) - 1],
        "partial_x": f"{x(len(buckets) - 1) - width / max(len(buckets) - 1, 1) / 2:.1f}",
        "partial_width": f"{width / max(len(buckets) - 1, 1) / 2 + 15:.1f}",
        "rows": [{**bucket, "values": [item["values"][index] for item in series]}
                 for index, bucket in enumerate(buckets)],
    }


def radar_chart(skills):
    if len(skills) < 3 or not any(row["current_share"] is not None for row in skills):
        return None

    def point(index, percent, radius=105):
        angle = -pi / 2 + 2 * pi * index / len(skills)
        return 180 + cos(angle) * radius * percent / 100, 145 + sin(angle) * radius * percent / 100

    def polygon(percentages):
        return " ".join(f"{x:.1f},{y:.1f}" for x, y in
                        (point(index, percent or 0) for index, percent in enumerate(percentages)))

    axes = []
    for index, skill in enumerate(skills):
        x, y = point(index, 100)
        tx, ty = point(index, 100, radius=124)
        axes.append({"x": f"{x:.1f}", "y": f"{y:.1f}", "tx": f"{tx:.1f}", "ty": f"{ty:.1f}",
                     "index": index + 1, "label": skill["label"]})
    return {"axes": axes, "rings": [polygon([step] * len(skills)) for step in (25, 50, 75, 100)],
            "current": polygon([row["current_share"] for row in skills]),
            "previous": polygon([row["previous_share"] for row in skills])
            if any(row["previous_share"] is not None for row in skills) else None}


def _series(items, buckets, label, predicate, shares=False):
    counts = Counter(item["bucket"] for item in items if predicate(item))
    totals = Counter(item["bucket"] for item in items)
    return {"label": label, "values": [share(counts[index], totals[index]) if shares else counts[index]
                                       for index in range(len(buckets))]}


def build_dashboard(queryset, values, kind="demand", now=None):
    now = now or timezone.now()
    period = values.get("period") or "week"
    previous_start, current_start, end = period_windows(period, now)
    starts = [shift_period(end, period, offset) for offset in range(-BUCKET_COUNTS[period] + 1, 1)]
    fmt = "%Y" if period == "year" else "%m.%Y" if period == "month" else "%d.%m"
    buckets = [{"start": start, "label": start.strftime(fmt), "partial": index == len(starts) - 1}
               for index, start in enumerate(starts)]
    queryset = queryset.filter(published_at__gte=starts[0], published_at__lte=now)
    if kind == "fullstack":
        queryset = queryset.filter(directions__slug="fullstack")
    elif values.get("direction"):
        queryset = queryset.filter(directions__slug=values["direction"])
    if values.get("grade"):
        queryset = queryset.filter(grade=values["grade"])
    if values.get("city"):
        queryset = queryset.filter(city__icontains=values["city"])
    if values.get("company"):
        queryset = queryset.filter(company_key=values["company"])
    rows, directions = [], dict(DIRECTION_NAMES)
    for vacancy in queryset.distinct().order_by("-published_at", "pk").prefetch_related("directions"):
        memberships = {direction.slug for direction in vacancy.directions.all()}
        directions.update({direction.slug: direction.name for direction in vacancy.directions.all()})
        skills = {skill for skill in vacancy.skills if isinstance(skill, str)} if isinstance(vacancy.skills, list) else set()
        if kind == "fullstack" and (
            not matches_stack(skills, values.get("frontend"), FRONTEND | MATRIX_FRONTEND)
            or not matches_stack(skills, values.get("backend"), BACKEND)
        ):
            continue
        rows.append({
            "id": vacancy.pk, "title": vacancy.title, "company": vacancy.company,
            "company_key": vacancy.company_key,
            "detail_url": vacancy.get_absolute_url(), "published_at": vacancy.published_at,
            "grade": vacancy.grade, "city": vacancy.city or "Не указан", "skills": skills,
            "directions": memberships, "salary_from": vacancy.salary_from, "salary_to": vacancy.salary_to,
            "salary_currency": vacancy.salary_currency, "salary_gross": vacancy.salary_gross,
            "bucket": bisect_right(starts, vacancy.published_at) - 1,
            "current": current_start <= vacancy.published_at < end,
            "previous": previous_start <= vacancy.published_at < current_start,
        })
    current, previous = _counts(rows)
    counts = Counter(skill for row in rows for skill in row["skills"])
    skills = [{"key": key, "label": SKILLS.get(key, key),
               **item_stats([row for row in rows if key in row["skills"]], rows)}
              for key in SKILLS]
    skills.sort(key=lambda row: (-row["count"], row["label"]))
    grade_counts = Counter(row["grade"] for row in rows)
    city_counts = Counter(row["city"] for row in rows)
    data = {
        "kind": kind, "period": period, "total": len(rows), "current": current, "previous": previous,
        "change": percentage_change(current, previous), "skill_count": len(counts),
        "start": starts[0], "end": now, "current_start": current_start,
        "current_end": end - timedelta(days=1), "previous_start": previous_start,
        "previous_end": current_start - timedelta(days=1), "buckets": buckets,
        "skills": skills, "salaries": salary_stats(rows), "latest": rows[:6],
        "grades": [{"key": key, "label": label, "count": grade_counts[key],
                    "share": share(grade_counts[key], len(rows)),
                    "width": round(grade_counts[key] * 100 / len(rows)) if rows else 0}
                   for key, label in Vacancy.Grade.choices],
        "cities": [{"label": city, "count": count, "share": share(count, len(rows)),
                    "width": round(count * 100 / len(rows))} for city, count in city_counts.most_common(10)],
    }
    employers = defaultdict(list)
    for row in rows:
        if row["company_key"]:
            employers[row["company_key"]].append(row)
    companies = []
    for key, members in employers.items():
        names = Counter(row["company"] for row in members)
        label = min(names, key=lambda name: (-names[name], name.casefold(), name))
        companies.append({"key": key, "label": company_name(key, label), **item_stats(members, rows)})
    companies.sort(key=lambda row: (-row["count"], row["label"].casefold(), row["key"]))
    data["company_count"] = len(companies)
    data["companies"] = [{**row, "rank": rank} for rank, row in enumerate(companies[:10], 1)]
    data["companies_chart"] = line_chart("companies", buckets, [
        _series(rows, buckets, company["label"], lambda row, key=company["key"]: row["company_key"] == key)
        for company in data["companies"]])
    if kind == "demand":
        direction_rows = [{"key": key, "label": label,
                           **item_stats([row for row in rows if key in row["directions"]], rows)}
                          for key, label in directions.items()
                          if not values.get("direction") or values["direction"] == key]
        direction_rows.sort(key=lambda row: (-row["count"], row["label"].casefold(), row["key"]))
        populated = [row for row in direction_rows if row["count"] or values.get("direction") == row["key"]]
        data["direction_count"] = sum(row["count"] > 0 for row in direction_rows)
        data["directions"] = [{**row, "rank": rank} for rank, row in enumerate(populated[:10], 1)]
        data["demand_chart"] = line_chart("demand", buckets, [
            _series(rows, buckets, item["label"], lambda row, key=item["key"]: key in row["directions"])
            for item in data["directions"]])
    elif kind == "skills":
        selected_key = values.get("skill") or (skills[0]["key"] if skills[0]["count"] else "java")
        data["selected"] = next(item for item in skills if item["key"] == selected_key)
        tracked = values.get("compare") or [item["key"] for item in skills if item["count"]][:6]
        data["tracked"] = [next(item for item in skills if item["key"] == key) for key in tracked]

        def predicate(row):
            return selected_key in row["skills"]
        data["skill_count_chart"] = line_chart("skill-count", buckets, [
            _series(rows, buckets, SKILLS[selected_key], predicate)])
        data["skill_share_chart"] = line_chart("skill-share", buckets, [
            _series(rows, buckets, SKILLS[selected_key], predicate, shares=True)], unit="%")
        data["skills_chart"] = line_chart("skills-comparison", buckets, [
            _series(rows, buckets, SKILLS[key], lambda row, key=key: key in row["skills"], shares=True)
            for key in tracked], unit="%")
        data["radar"] = radar_chart(data["tracked"])
        data["latest"] = [row for row in rows if predicate(row)][:6]
    else:
        data.update(_fullstack(rows, buckets, skills))
    return data


def _fullstack(rows, buckets, skills):
    frontend = _stack_stats(rows, rows, FRONTEND)
    backend = _stack_stats(rows, rows, BACKEND)
    pairs, matrix = [], []
    maximum = 1
    for fe_key, (fe_label, _) in MATRIX_FRONTEND.items():
        cells = []
        for be_key, (be_label, _) in BACKEND.items():
            count = sum(matches_stack(row["skills"], fe_key, MATRIX_FRONTEND)
                        and matches_stack(row["skills"], be_key, BACKEND) for row in rows)
            cell = {"frontend": fe_key, "backend": be_key, "count": count, "share": share(count, len(rows)),
                    "label": f"{fe_label} + {be_label}"}
            maximum = max(maximum, count)
            cells.append(cell)
            if count:
                pairs.append(cell)
        matrix.append({"label": fe_label, "cells": cells})
    for row in matrix:
        for cell in row["cells"]:
            cell["heat"] = min(5, max(1, round(cell["count"] / maximum * 5))) if cell["count"] else 0
    pairs.sort(key=lambda item: (-item["count"], item["label"]))
    with_both = sum(any(matches_stack(row["skills"], key, MATRIX_FRONTEND) for key in MATRIX_FRONTEND)
                    and any(matches_stack(row["skills"], key, BACKEND) for key in BACKEND) for row in rows)
    data = {"frontend": frontend, "backend": backend, "matrix": matrix,
            "backend_columns": [value[0] for value in BACKEND.values()], "pairs": pairs[:8],
            "top_frontend": next((row for row in frontend
                                  if row["count"] and row["key"] not in ("javascript", "typescript")),
                                 next((row for row in frontend if row["count"]), None)),
            "top_backend": next((row for row in backend if row["count"]), None), "with_both": with_both,
            "technology_groups": [{"label": label, "rows": [row for row in skills if row["key"] in keys and row["count"]]}
                                  for label, keys in (("Frontend-технологии", FRONTEND_SKILLS),
                                                      ("Backend-технологии", BACKEND_SKILLS),
                                                      ("Инфраструктура и практики", INFRA_SKILLS))]}
    for name, definitions, stats in (("frontend", FRONTEND, frontend), ("backend", BACKEND, backend)):
        selected = [item for item in stats if item["count"]][:6]
        data[f"{name}_chart"] = line_chart(f"fullstack-{name}", buckets, [
            _series(rows, buckets, item["label"],
                    lambda row, key=item["key"]: matches_stack(row["skills"], key, definitions), shares=True)
            for item in selected], unit="%")
    return data
