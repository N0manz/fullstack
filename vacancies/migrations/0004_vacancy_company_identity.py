import re
import unicodedata

from django.db import migrations, models


def classify_existing(apps, schema_editor):
    # Frozen aliases: migrations must not change when the live catalogue is extended.
    aliases = {
        "yandex": ("яндекс", "yandex"),
        "sber": ("сбер", "сбербанк", "sber", "sberbank"),
        "tbank": ("т банк", "t bank", "тинькофф", "tinkoff"),
        "alfabank": ("альфа банк", "альфабанк", "alfa bank", "alfabank"),
    }
    Vacancy = apps.get_model("vacancies", "Vacancy")
    queryset = Vacancy.objects.using(schema_editor.connection.alias)
    for name in queryset.order_by().values_list("company", flat=True).distinct().iterator():
        normalized = " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", name).casefold().replace("ё", "е")))
        words = normalized.split()
        while words and words[0] in {"ооо", "ао", "пао", "зао", "оао"}:
            words.pop(0)
        normalized = " ".join(words)
        for key, names in aliases.items():
            if any(normalized == alias or normalized.startswith(alias + " ") for alias in names):
                queryset.filter(company=name).update(company_key=key)
                break


class Migration(migrations.Migration):
    dependencies = [("vacancies", "0003_alter_vacancy_city")]
    operations = [
        migrations.AddField(
            model_name="vacancy", name="hh_employer_id",
            field=models.CharField("ID работодателя на hh.ru", max_length=32, blank=True, default="", db_index=True),
        ),
        migrations.AddField(
            model_name="vacancy", name="company_key",
            field=models.CharField("компания для аналитики", max_length=20, blank=True, default="", db_index=True,
                                   editable=False, choices=[("yandex", "Яндекс"), ("sber", "Сбер"),
                                                            ("tbank", "Т-Банк"), ("alfabank", "Альфа-Банк")]),
        ),
        migrations.RunPython(classify_existing, migrations.RunPython.noop),
    ]
