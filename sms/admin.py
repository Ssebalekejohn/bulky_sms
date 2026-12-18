from django.contrib import admin
from .models import SMSCampaign, SMSRecipient, Contact, SMSLog


@admin.register(SMSCampaign)
class SMSCampaignAdmin(admin.ModelAdmin):
    list_display = ('name', 'user', 'status', 'total_recipients', 'sent_count', 'scheduled_at', 'created_at')
    list_filter = ('status',)


@admin.register(Contact)
class ContactAdmin(admin.ModelAdmin):
    list_display = ('name', 'phone', 'group', 'user', 'created_at')
    list_filter = ('group',)


@admin.register(SMSLog)
class SMSLogAdmin(admin.ModelAdmin):
    list_display = ('user', 'phone', 'status', 'source', 'credits_used', 'created_at')
    list_filter = ('status', 'source')
