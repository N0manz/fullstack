from django import forms
from .models import Vacancy
from .services.search import direction_choices


class VacancyFilterForm(forms.Form):
    q = forms.CharField(label="Поиск", required=False, max_length=200, widget=forms.TextInput(attrs={
        "placeholder": "Должность, компания или навык", "type": "search",
    }))
    direction = forms.ChoiceField(label="Направление", required=False)
    grade = forms.ChoiceField(label="Грейд", required=False, choices=[("", "Все грейды"), *Vacancy.Grade.choices])
    city = forms.CharField(label="Город", required=False, max_length=150,
                           widget=forms.TextInput(attrs={"placeholder": "Любой город"}))
    period = forms.ChoiceField(label="Период динамики", required=False, initial="week", choices=[
        ("day", "День"), ("week", "Неделя"), ("month", "Месяц"),
    ])
    sort = forms.ChoiceField(label="Сортировка", required=False, choices=[
        ("newest", "Сначала новые"), ("oldest", "Сначала старые"),
        ("title", "По названию"), ("company", "По компании"),
    ])
    available = forms.BooleanField(label="Без моего активного плана отклика", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["direction"].choices = [("", "Все направления"), *direction_choices()]
