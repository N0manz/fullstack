from django.db import migrations, models
from django.db.models import F
from django.utils.text import slugify


class AddStoredGeneratedField(migrations.AddField):
    """SQLite cannot ALTER ADD a STORED column; rebuild with Django's schema editor."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "sqlite":
            old_model = from_state.apps.get_model(app_label, self.model_name)
            new_model = to_state.apps.get_model(app_label, self.model_name)
            schema_editor._remake_table(old_model, create_field=new_model._meta.get_field(self.name))
        else:
            super().database_forwards(app_label, schema_editor, from_state, to_state)


def fill_slugs(apps, schema_editor):
    Vacancy = apps.get_model("vacancies", "Vacancy")
    for vacancy in Vacancy.objects.using(schema_editor.connection.alias).all().iterator():
        vacancy.slug = f"{slugify(vacancy.title)[:120] or 'vacancy'}-{vacancy.external_id}"
        vacancy.save(update_fields=["slug"])


class Migration(migrations.Migration):
    dependencies = [("vacancies", "0001_initial")]
    operations = [
        migrations.AddField("vacancy", "slug", models.SlugField(
            "код страницы", max_length=160, unique=True, blank=True, null=True)),
        migrations.RunPython(fill_slugs, migrations.RunPython.noop),
        migrations.AlterField("vacancy", "slug", models.SlugField(
            "код страницы", max_length=160, unique=True, blank=True)),
        AddStoredGeneratedField("vacancy", "salary_span", models.GeneratedField(
            expression=F("salary_to") - F("salary_from"), output_field=models.BigIntegerField(),
            db_persist=True, null=True, verbose_name="разница границ зарплаты")),
    ]
