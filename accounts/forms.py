import re

from django import forms
from django.core.exceptions import ValidationError
from allauth.account.forms import SignupForm, LoginForm

from .models import User


class CustomSignupForm(SignupForm):
    full_name = forms.CharField(max_length=100, label="Full Name")
    phone = forms.CharField(max_length=20, required=False, label="Phone Number")

    def save(self, request):
        user = super().save(request)
        user.full_name = self.cleaned_data.get("full_name", "").strip()
        user.phone = self.cleaned_data.get("phone", "").strip()
        user.save(update_fields=["full_name", "phone"])
        return user


class CustomLoginForm(LoginForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["login"].label = "Email or Phone"
        self.fields["login"].widget.attrs.update({"placeholder": "Email or 0803..."})

    def clean_login(self):
        login_value = (self.cleaned_data.get("login") or "").strip()
        if "@" in login_value:
            return login_value.lower()

        # Compare phone numbers after removing formatting, so +234..., 234...,
        # and a number containing spaces/dashes resolve consistently.
        digits = re.sub(r"\D", "", login_value)
        if not digits:
            raise ValidationError("Enter a valid email address or phone number.")
        for user in User.objects.exclude(phone="").only("email", "phone"):
            if re.sub(r"\D", "", user.phone) == digits:
                return user.email
        raise ValidationError("No account with this phone number.")
