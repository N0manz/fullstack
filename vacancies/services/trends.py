from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Q
from django.utils import timezone


def previous_month(value):
    return value.replace(year=value.year - 1, month=12) if value.month == 1 else value.replace(month=value.month - 1)


def period_windows(period, now=None):
    today = timezone.localtime(now or timezone.now()).date()
    if period == "day":
        end = today
        current = end - timedelta(days=1)
        previous = current - timedelta(days=1)
    elif period == "year":
        end = today.replace(month=1, day=1)
        current = end.replace(year=end.year - 1)
        previous = current.replace(year=current.year - 1)
    elif period == "month":
        end = today.replace(day=1)
        current = previous_month(end)
        previous = previous_month(current)
    else:
        end = today - timedelta(days=today.weekday())
        current = end - timedelta(days=7)
        previous = current - timedelta(days=7)
    tz = timezone.get_current_timezone()
    return tuple(timezone.make_aware(datetime.combine(d, time.min), tz) for d in (previous, current, end))


def vacancy_trend(queryset, period="week", now=None):
    previous_start, current_start, end = period_windows(period, now)
    counts = queryset.aggregate(
        current=Count("pk", distinct=True, filter=Q(published_at__gte=current_start, published_at__lt=end)),
        previous=Count("pk", distinct=True, filter=Q(published_at__gte=previous_start, published_at__lt=current_start)),
    )
    current, previous = counts["current"], counts["previous"]
    percentage = None
    state = "empty" if current == 0 and previous == 0 else "insufficient"
    if previous:
        percentage = (Decimal(current - previous) * 100 / previous).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        state = "up" if current > previous else "down" if current < previous else "flat"
    return {
        **counts, "percentage": percentage, "state": state,
        "current_start": current_start, "current_end": end - timedelta(days=1),
        "previous_start": previous_start, "previous_end": current_start - timedelta(days=1),
        "current_end_exclusive": end, "previous_end_exclusive": current_start,
        "period_name": {"day": "день", "week": "неделю", "month": "месяц", "year": "год"}.get(period, "неделю"),
    }
