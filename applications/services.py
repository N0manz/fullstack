from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Application


def save_application_form(form):
    with transaction.atomic():
        application = form.save(commit=False)
        if application.pk:
            try:
                current = Application.objects.select_for_update().get(pk=application.pk)
            except Application.DoesNotExist:
                raise ValidationError("План уже удалён. Обновите список.") from None
            if current.status != Application.Status.ACTIVE:
                raise ValidationError("Изменять можно только активный план.")
        application.full_clean()
        application.save()
        form.save_m2m()
    return application


def delete_application(*, pk, user):
    """Explicit API deletion of an owner's plan; cancellation retains history instead."""
    with transaction.atomic():
        application = Application.objects.select_for_update().for_user(user).filter(pk=pk).first()
        if application is not None:
            application.delete()
        return application is not None
