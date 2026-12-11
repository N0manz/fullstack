from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import BooleanField, Case, Count, F, Max, Min, Q, Value, When
from django.urls import reverse
from django.utils import timezone

from core.models import TimestampedModel
from core.validators import validate_note


class ApplicationQuerySet(models.QuerySet):
    def active(self):
        return self.filter(status=Application.Status.ACTIVE)

    def cancelled(self):
        return self.filter(status=Application.Status.CANCELLED)

    def completed(self):
        return self.filter(status=Application.Status.COMPLETED)

    def for_user(self, user):
        return self.filter(user=user)

    def for_date(self, date):
        return self.filter(scheduled_for=date)

    def with_related(self):
        return self.select_related("user", "vacancy")

    def for_cards(self):
        return self.annotate(
            vacancy_title=F("vacancy__title"), company_name=F("vacancy__company"),
            vacancy_slug=F("vacancy__slug"),
            is_overdue=Case(When(status=Application.Status.ACTIVE, scheduled_for__lt=timezone.localdate(),
                                 then=Value(True)), default=Value(False), output_field=BooleanField()),
        ).values("id", "status", "scheduled_for", "note", "vacancy_title", "company_name", "vacancy_slug", "is_overdue")

    def statistics(self):
        return self.aggregate(
            total=Count("pk"), active=Count("pk", filter=Q(status=Application.Status.ACTIVE)),
            cancelled=Count("pk", filter=Q(status=Application.Status.CANCELLED)),
            completed=Count("pk", filter=Q(status=Application.Status.COMPLETED)),
            first_date=Min("scheduled_for"), last_date=Max("scheduled_for"),
        )


class Application(TimestampedModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Запланирован"
        CANCELLED = "cancelled", "Отменён"
        COMPLETED = "completed", "Выполнен"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                             related_name="applications", verbose_name="пользователь")
    vacancy = models.ForeignKey("vacancies.Vacancy", on_delete=models.PROTECT,
                                related_name="applications", verbose_name="вакансия")
    scheduled_for = models.DateField("дата отклика", db_index=True)
    note = models.TextField("заметка", max_length=3000, blank=True, validators=[validate_note])
    status = models.CharField("статус", max_length=12, choices=Status, default=Status.ACTIVE, db_index=True)
    objects = ApplicationQuerySet.as_manager()

    class Meta:
        ordering = ("scheduled_for", "pk")
        verbose_name = "план отклика"
        verbose_name_plural = "планы откликов"
        permissions = [("view_plan_statistics", "Может просматривать сводку по планам откликов")]
        constraints = [models.UniqueConstraint(
            fields=["user", "vacancy"], condition=Q(status="active"), name="one_active_application_per_user_vacancy",
        )]

    def clean(self):
        super().clean()
        if self.status == self.Status.ACTIVE:
            if self.scheduled_for and self.scheduled_for < timezone.localdate():
                raise ValidationError({"scheduled_for": "Дата запланированного отклика не может быть в прошлом."})
            if self.user_id and self.vacancy_id:
                conflicts = Application.objects.active().filter(user_id=self.user_id, vacancy_id=self.vacancy_id)
                if self.pk:
                    conflicts = conflicts.exclude(pk=self.pk)
                if conflicts.exists():
                    raise ValidationError("У вас уже есть активный план отклика на эту вакансию.")

    def cancel(self):
        return self._transition(self.Status.CANCELLED)

    def complete(self):
        return self._transition(self.Status.COMPLETED)

    def _transition(self, target):
        updated = Application.objects.filter(pk=self.pk).active().update(status=target, updated_at=timezone.now())
        self.refresh_from_db()
        return bool(updated)

    def get_absolute_url(self):
        return reverse("application-detail", kwargs={"pk": self.pk})

    def __str__(self):
        return f"{self.user} · {self.vacancy} · {self.scheduled_for:%d.%m.%Y}"
