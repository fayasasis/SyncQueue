from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from apps.accounts.models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = (
        *UserAdmin.fieldsets,
        ("SyncQueue profile", {"fields": ("display_name", "avatar_color")}),
    )
    add_fieldsets = (
        *UserAdmin.add_fieldsets,
        ("SyncQueue profile", {"fields": ("email", "display_name", "avatar_color")}),
    )
    list_display = (*UserAdmin.list_display, "display_name", "avatar_color")
