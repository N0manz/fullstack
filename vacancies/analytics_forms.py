from django import forms

from .models import Vacancy
from .companies import company_catalog
from .services.search import direction_choices
from .skills import BACKEND, FRONTEND, MATRIX_FRONTEND, PERIOD_CHOICES, SKILL_CHOICES


class AnalyticsFilterForm(forms.Form):
    period = forms.ChoiceField(label="Шаг графика", choices=PERIOD_CHOICES, initial="week")
    direction = forms.ChoiceField(label="Направление", required=False)
    company = forms.ChoiceField(label="Компания", required=False)
    grade = forms.ChoiceField(label="Грейд", required=False, choices=[("", "Все грейды"), *Vacancy.Grade.choices])
    city = forms.CharField(label="Город", required=False, max_length=250,
                           widget=forms.TextInput(attrs={"placeholder": "Любой город"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["direction"].choices = [("", "Все направления"), *direction_choices()]
        self.company_catalog = company_catalog()
        self.fields["company"].choices = [("", "Все компании"), *[(c.key, c.name) for c in self.company_catalog.values()]]


class SkillsFilterForm(AnalyticsFilterForm):
    skill = forms.ChoiceField(label="Навык для анализа", required=False,
                              choices=[("", "Самый частый в выборке"), *SKILL_CHOICES])
    compare = forms.MultipleChoiceField(label="Навыки для сравнения", required=False, choices=SKILL_CHOICES,
                                        widget=forms.CheckboxSelectMultiple)

    def clean_compare(self):
        values = list(dict.fromkeys(self.cleaned_data["compare"]))
        if len(values) > 6:
            raise forms.ValidationError("Выберите не более 6 навыков для сравнения.")
        return values


class FullstackFilterForm(AnalyticsFilterForm):
    frontend = forms.ChoiceField(label="Frontend", required=False, choices=[
        ("", "Все стеки"), *[(key, value[0]) for key, value in FRONTEND.items()],
        ("ts_js", MATRIX_FRONTEND["ts_js"][0]),
    ])
    backend = forms.ChoiceField(label="Backend", required=False, choices=[
        ("", "Все стеки"), *[(key, value[0]) for key, value in BACKEND.items()],
    ])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.pop("direction")
