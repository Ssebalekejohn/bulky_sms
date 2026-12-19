from django.contrib import admin
from .models import SMSCampaign, SMSRecipient, Contact, SMSLog


@admin.register(SMSCampaign)
class SMSCampaignAdmin(admin.ModelAdmin):
    list_display = ('name', 'user', 'status', 'total_recipients', 'sent_count', 'failed_count', 'credits_used', 'scheduled_at', 'created_at')
    list_filter = ('status', 'source')
    search_fields = ('name', 'user__username', 'message')


@admin.register(Contact)
class ContactAdmin(admin.ModelAdmin):
    list_display = ('name', 'phone', 'group', 'user', 'created_at')
    list_filter = ('group',)
    search_fields = ('name', 'phone', 'user__username')


@admin.register(SMSLog)
class SMSLogAdmin(admin.ModelAdmin):
    list_display = ('user', 'phone', 'status', 'source', 'credits_used', 'created_at')
    list_filter = ('status', 'source')
    search_fields = ('phone', 'user__username')
