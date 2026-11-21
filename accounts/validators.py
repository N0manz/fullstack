from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible


@deconstructible
class ImageUploadValidator:
    def __init__(self, max_bytes=2 * 1024 * 1024):
        self.max_bytes = max_bytes

    def __call__(self, value):
        if value.size > self.max_bytes:
            raise ValidationError("Размер изображения не должен превышать 2 МБ.", code="image_too_large")
