from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Application


def save_application_form(form):
    with transaction.atomic():
        application = form.save(commit=False)
        if application.pk:
            current = Application.objects.select_for_update().get(pk=application.pk)
            if current.status != Application.Status.ACTIVE:
                raise ValidationError("Изменять можно только активный план.")
        application.full_clean()
        application.save()
        form.save_m2m()
    return application
