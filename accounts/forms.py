from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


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
