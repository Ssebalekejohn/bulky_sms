from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, ProductApp, MessageTemplate


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ('username', 'email', 'phone', 'company', 'is_active', 'date_joined')
    fieldsets = UserAdmin.fieldsets + (
        ('SMS Platform', {'fields': ('phone', 'company', 'sender_id', 'api_key')}),
    )


@admin.register(ProductApp)
class ProductAppAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'user', 'default_sender_id', 'default_from_email', 'daily_credit_limit', 'is_active', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'slug', 'user__username', 'default_from_email')


@admin.register(MessageTemplate)
class MessageTemplateAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'channel', 'app', 'user', 'updated_at')
    list_filter = ('channel',)
    search_fields = ('name', 'slug', 'subject', 'user__username')
