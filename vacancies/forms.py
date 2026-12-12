from django import forms
from .models import Vacancy
from .companies import company_catalog
from .services.search import direction_choices
from .skills import BACKEND, FRONTEND, MATRIX_FRONTEND, PERIOD_CHOICES, SKILL_CHOICES


class VacancyFilterForm(forms.Form):
    q = forms.CharField(label="Поиск", required=False, max_length=200, widget=forms.TextInput(attrs={
        "placeholder": "Должность, компания или навык", "type": "search",
    }))
    direction = forms.ChoiceField(label="Направление", required=False)
    company = forms.ChoiceField(label="Компания", required=False)
    grade = forms.ChoiceField(label="Грейд", required=False, choices=[("", "Все грейды"), *Vacancy.Grade.choices])
    city = forms.CharField(label="Город", required=False, max_length=250,
                           widget=forms.TextInput(attrs={"placeholder": "Любой город"}))
    skill = forms.ChoiceField(label="Навык", required=False, choices=[("", "Все навыки"), *SKILL_CHOICES])
    period = forms.ChoiceField(label="Период динамики", required=False, initial="week", choices=PERIOD_CHOICES)
    sort = forms.ChoiceField(label="Сортировка", required=False, choices=[
        ("newest", "Сначала новые"), ("oldest", "Сначала старые"),
        ("title", "По названию"), ("company", "По компании"),
    ])
    available = forms.BooleanField(label="Без моего активного плана отклика", required=False)
    frontend = forms.ChoiceField(required=False, widget=forms.HiddenInput, choices=[
        ("", "Все Frontend-стеки"), *[(key, item[0]) for key, item in (FRONTEND | MATRIX_FRONTEND).items()],
    ])
    backend = forms.ChoiceField(required=False, widget=forms.HiddenInput, choices=[
        ("", "Все Backend-стеки"), *[(key, item[0]) for key, item in BACKEND.items()],
    ])
    date_from = forms.DateField(label="Публикации с", required=False, widget=forms.HiddenInput)
    date_to = forms.DateField(label="Публикации по", required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["direction"].choices = [("", "Все направления"), *direction_choices()]
        self.company_catalog = company_catalog()
        self.fields["company"].choices = [("", "Все компании"), *[(c.key, c.name) for c in self.company_catalog.values()]]

    def clean(self):
        values = super().clean()
        if values.get("date_from") and values.get("date_to") and values["date_from"] > values["date_to"]:
            raise forms.ValidationError("Начало окна публикаций должно быть не позже его конца.")
        return values


class CompanySyncForm(forms.Form):
    company = forms.ChoiceField(required=False)
    next = forms.CharField(required=False, max_length=2000)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["company"].choices = [("", "Весь рынок"), *[
            (c.key, c.name) for c in company_catalog().values() if c.employer_id
        ]]
