from django import forms
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm

from . import throttle
from .models import User


class SignInForm(AuthenticationForm):
    """Refuses to check the password at all after too many failures."""

    def clean(self):
        email = self.cleaned_data.get("username") or ""
        if throttle.is_blocked(self.request, email):
            raise forms.ValidationError("Too many failed attempts. Try again in 15 minutes.")
        try:
            cleaned_data = super().clean()
        except forms.ValidationError:
            throttle.record_failure(self.request, email)
            raise
        throttle.reset(self.request, email)
        return cleaned_data


class SignUpForm(BaseUserCreationForm):
    class Meta:
        model = User
        fields = ["name", "email"]
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Django focuses the email field, but here the name comes first.
        self.fields["email"].widget.attrs.pop("autofocus", None)
        self.fields["name"].widget.attrs["autofocus"] = True

    def clean_email(self):
        return User.objects.normalize_email(self.cleaned_data["email"])
