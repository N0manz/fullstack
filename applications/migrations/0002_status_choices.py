from django.db import migrations, models


def convert_flags(apps, schema_editor):
    Application = apps.get_model("applications", "Application")
    queryset = Application.objects.using(schema_editor.connection.alias)
    queryset.filter(is_cancelled=True).update(status="cancelled")
    queryset.filter(is_cancelled=False).update(status="active")


def restore_flags(apps, schema_editor):
    Application = apps.get_model("applications", "Application")
    queryset = Application.objects.using(schema_editor.connection.alias)
    queryset.update(is_cancelled=False)
    queryset.filter(status="cancelled").update(is_cancelled=True)


class Migration(migrations.Migration):
    dependencies = [("applications", "0001_initial")]
    operations = [
        migrations.AddField("application", "status", models.CharField(
            "статус", max_length=12, db_index=True, default="active", choices=[
                ("active", "Запланирован"), ("cancelled", "Отменён"), ("completed", "Выполнен")])),
        migrations.RunPython(convert_flags, restore_flags),
        migrations.RemoveField("application", "is_cancelled"),
        migrations.AddConstraint("application", models.UniqueConstraint(
            fields=["user", "vacancy"], condition=models.Q(status="active"),
            name="one_active_application_per_user_vacancy")),
    ]
