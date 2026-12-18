from django.contrib import admin
from .models import EmailCampaign, EmailRecipient, EmailContact, EmailLog, SenderDomain


@admin.register(EmailCampaign)
class EmailCampaignAdmin(admin.ModelAdmin):
    list_display = ('name', 'user', 'subject', 'status', 'total_recipients', 'sent_count', 'created_at')
    list_filter = ('status',)


@admin.register(EmailContact)
class EmailContactAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'group', 'user', 'created_at')
    list_filter = ('group',)


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display = ('user', 'to_email', 'subject', 'status', 'source', 'created_at')
    list_filter = ('status', 'source')


@admin.register(SenderDomain)
class SenderDomainAdmin(admin.ModelAdmin):
    list_display = ('domain', 'user', 'dkim_selector', 'spf_verified', 'dkim_verified', 'is_verified', 'created_at')
    list_filter = ('is_verified', 'spf_verified', 'dkim_verified')
    exclude = ('dkim_private_key',)
