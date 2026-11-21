from django.core.exceptions import ValidationError


def validate_note(value):
    if "\x00" in value:
        raise ValidationError("Текст содержит недопустимый символ.", code="invalid_character")
