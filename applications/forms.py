from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from vacancies.models import Vacancy
from .models import Application

APPLICATION_SORTS = {
    "date": ("scheduled_for", "pk"), "date_desc": ("-scheduled_for", "-pk"),
    "company": ("vacancy__company", "scheduled_for", "pk"), "newest": ("-created_at", "-pk"),
}


class ApplicationFilterForm(forms.Form):
    q = forms.CharField(label="Поиск", required=False, max_length=200,
                        widget=forms.TextInput(attrs={"placeholder": "Вакансия, компания, заметка"}))
    date = forms.DateField(label="Дата", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    status = forms.ChoiceField(label="Статус", required=False,
                               choices=[("", "Все статусы"), *Application.Status.choices])
    sort = forms.ChoiceField(label="Сортировка", required=False, choices=[
        ("date", "Сначала ближайшие"), ("date_desc", "Сначала дальние"),
        ("company", "По компании"), ("newest", "Сначала созданные"),
    ])


class ApplicationForm(forms.ModelForm):
    class Meta:
        model = Application
        fields = ("vacancy", "scheduled_for", "note")
        widgets = {
            "scheduled_for": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "note": forms.Textarea(attrs={"rows": 4, "placeholder": "Что подготовить к отклику"}),
        }
        help_texts = {"scheduled_for": "Сегодня или позже. Отмена плана сохраняет его в истории.",
                      "note": "До 3000 символов. Видно только вам и администратору."}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.user = user
        self.fields["vacancy"].queryset = Vacancy.objects.order_by("title", "external_id")
        self.fields["vacancy"].empty_label = "Выберите сохранённую вакансию"

    def clean_scheduled_for(self):
        date = self.cleaned_data["scheduled_for"]
        if date < timezone.localdate():
            raise ValidationError("Дата отклика не может быть в прошлом.")
        return date

    def clean(self):
        cleaned = super().clean()
        vacancy, date = cleaned.get("vacancy"), cleaned.get("scheduled_for")
        if vacancy and date and date < timezone.localtime(vacancy.published_at).date():
            raise ValidationError("Нельзя запланировать отклик до даты публикации вакансии.")
        return cleaned
