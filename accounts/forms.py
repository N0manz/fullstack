from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import Profile, User


class LoginForm(AuthenticationForm):
    username = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={
        "autocomplete": "username", "placeholder": "you@example.com", "autofocus": True,
    }))

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()


class RegisterForm(UserCreationForm):
    first_name = forms.CharField(label="Как вас зовут", max_length=150, widget=forms.TextInput(attrs={
        "autocomplete": "given-name", "placeholder": "Ваше имя",
    }))
    email = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={
        "autocomplete": "email", "placeholder": "you@example.com",
    }))

    class Meta:
        model = User
        fields = ("first_name", "email", "password1", "password2")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Этот email уже зарегистрирован.")
        return email


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("avatar", "bio")
        widgets = {"bio": forms.Textarea(attrs={"rows": 4})}
        help_texts = {"avatar": "JPEG, PNG или WebP, до 2 МБ и 4000 × 4000 пикселей.", "bio": "До 1000 символов."}

    def clean_avatar(self):
        avatar = self.cleaned_data.get("avatar")
        image = getattr(avatar, "image", None)
        if image is not None:
            if image.format not in ("JPEG", "PNG", "WEBP"):
                raise forms.ValidationError("Выберите JPEG, PNG или WebP.")
            if image.width > 4000 or image.height > 4000:
                raise forms.ValidationError("Размер изображения не должен превышать 4000 × 4000 пикселей.")
        return avatar


class ProfileEditForm(ProfileForm):
    first_name = forms.CharField(label="Имя для отображения", max_length=150, required=False)

    class Meta(ProfileForm.Meta):
        fields = ("first_name", "contact_email", "avatar", "bio")
        help_texts = {**ProfileForm.Meta.help_texts, "contact_email": "Для профиля. Email для входа остаётся прежним."}
