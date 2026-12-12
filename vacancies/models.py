from django.conf import settings
from django.db import models
from django.db.models import F
from django.urls import reverse
from django.utils.text import slugify
from .companies import company_identity, company_name


class Direction(models.Model):
    slug = models.CharField(max_length=20, primary_key=True)
    name = models.CharField("название", max_length=50)

    class Meta:
        ordering = ("slug",)
        verbose_name = "направление"
        verbose_name_plural = "направления"

    def __str__(self):
        return self.name


class Vacancy(models.Model):
    class Grade(models.TextChoices):
        JUNIOR = "junior", "Junior"
        MIDDLE = "middle", "Middle"
        SENIOR = "senior", "Senior"
        LEAD = "lead", "Lead"

    external_id = models.CharField("ID на hh.ru", max_length=32, primary_key=True)
    title = models.CharField("название", max_length=500)
    slug = models.SlugField("код страницы", max_length=160, unique=True, blank=True)
    company = models.CharField("компания", max_length=300)
    hh_employer_id = models.CharField("ID работодателя на hh.ru", max_length=32, blank=True, default="", db_index=True)
    company_key = models.CharField("компания для аналитики", max_length=64,
                                   blank=True, default="", db_index=True, editable=False)
    directions = models.ManyToManyField(Direction, related_name="vacancies", verbose_name="направления")
    grade = models.CharField("грейд", choices=Grade, max_length=10)
    skills = models.JSONField("навыки", default=list)
    city = models.CharField("город", max_length=250)
    salary_from = models.PositiveBigIntegerField("зарплата от", null=True, blank=True)
    salary_to = models.PositiveBigIntegerField("зарплата до", null=True, blank=True)
    salary_currency = models.CharField("валюта", max_length=10, default="RUR")
    salary_gross = models.BooleanField("до вычета налогов", null=True, blank=True)
    salary_span = models.GeneratedField(
        expression=F("salary_to") - F("salary_from"), output_field=models.BigIntegerField(),
        db_persist=True, null=True, verbose_name="разница границ зарплаты",
    )
    url = models.URLField("ссылка", max_length=500)
    published_at = models.DateTimeField("опубликована", db_index=True)
    first_seen_at = models.DateTimeField("впервые сохранена", auto_now_add=True)
    fetched_at = models.DateTimeField("обновлена", auto_now=True)

    class Meta:
        ordering = ("-published_at", "external_id")
        indexes = [models.Index(fields=["grade", "-published_at"])]
        verbose_name = "вакансия"
        verbose_name_plural = "вакансии"

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        self.company_key = company_identity(self.company, self.hh_employer_id)
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"company_key"}
        if not self.slug:
            self.slug = f"{slugify(self.title)[:120] or 'vacancy'}-{self.external_id}"
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"slug"}
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("vacancy-detail", kwargs={"slug": self.slug})

    def get_company_key_display(self):
        return company_name(self.company_key, self.company)


class SyncRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "Выполняется"
        COMPLETED = "completed", "Завершён"
        PARTIAL = "partial", "Частично"
        FAILED = "failed", "Ошибка"

    status = models.CharField("статус", max_length=12, choices=Status, default=Status.RUNNING)
    started_at = models.DateTimeField("начат", auto_now_add=True)
    finished_at = models.DateTimeField("завершён", null=True, blank=True)
    fetched_count = models.PositiveIntegerField("получено уникальных", default=0)
    created_count = models.PositiveIntegerField("новых", default=0)
    error = models.TextField("подробности", blank=True)
    initiated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.SET_NULL, verbose_name="запустил")

    class Meta:
        ordering = ("-started_at",)
        constraints = [models.UniqueConstraint(
            fields=["status"], condition=models.Q(status="running"), name="one_running_sync",
        )]
        verbose_name = "сбор вакансий"
        verbose_name_plural = "история сбора"
