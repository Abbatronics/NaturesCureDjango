from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, EmailOTP

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # Wetin you go see for list - all users wey don signup
    list_display = ("email", "full_name", "phone", "country_code", "currency", "is_active", "is_staff", "date_joined")
    list_display_links = ("email", "full_name")
    list_filter = ("country_code", "currency", "is_active", "is_staff", "date_joined")
    search_fields = ("email", "full_name", "phone")
    ordering = ("-date_joined",)
    # date_hierarchy = "date_joined"  # MySQL timezone tables not loaded
    readonly_fields = ("date_joined", "last_login")

    # When you click one user, wetin you go see
    # FIXED: date_joined comot from here, e don go readonly_fields for up
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal Info", {"fields": ("full_name", "phone", "country_code", "currency")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Important Dates", {"fields": ("last_login", "date_joined")}),
    )

    # When you click "Add User" for admin
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("email", "full_name", "phone", "country_code", "currency", "password1", "password2"),
        }),
    )

@admin.register(EmailOTP)
class EmailOTPAdmin(admin.ModelAdmin):
    # So you fit see all OTP codes wey don send
    list_display = ("email", "code", "is_used", "created_at")
    list_filter = ("is_used", "created_at")
    search_fields = ("email", "code")
    ordering = ("-created_at",)
    readonly_fields = ("created_at",)