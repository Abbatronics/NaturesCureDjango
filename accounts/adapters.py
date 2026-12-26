from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter


    

class CustomAccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        return False
    def get_logout_redirect_url(self, request):
        return '/accounts/login/'

    def get_login_redirect_url(self, request):
        return '/'

    def save_user(self, request, user, form, commit=True):
        user = super().save_user(request, user, form, commit=False)
        user.full_name = form.cleaned_data.get("full_name", "").strip()
        user.phone = form.cleaned_data.get("phone", "").strip()
        if commit:
            user.save()
        return user


class CustomSocialAccountAdapter(DefaultSocialAccountAdapter):
    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        if not user.full_name:
            user.full_name = f"{data.get('first_name', '')} {data.get('last_name', '')}".strip()
        # Do not set a made-up is_verified attribute; the User model has no such field.
        # allauth handles provider/email verification through its own EmailAddress model.
        return user
