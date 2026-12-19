from django.db import models
from django.conf import settings


class Contact(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='contacts')
    name = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20)
    group = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'phone')
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.phone})'


class SMSCampaign(models.Model):
    STATUS = [
        ('draft', 'Draft'),
        ('scheduled', 'Scheduled'),
        ('sending', 'Sending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='campaigns')
    app = models.ForeignKey('accounts.ProductApp', null=True, blank=True, on_delete=models.SET_NULL, related_name='sms_campaigns')
    name = models.CharField(max_length=100)
    message = models.TextField(max_length=1600)
    sender_id = models.CharField(max_length=11, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='draft')
    scheduled_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    total_recipients = models.PositiveIntegerField(default=0)
    sent_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    credits_used = models.PositiveIntegerField(default=0)
    source = models.CharField(max_length=20, default='web', choices=[('web', 'Web'), ('api', 'API')])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.name} ({self.status})'

    @property
    def sms_parts(self):
        """Calculate number of SMS parts using configured character length."""
        from billing.models import SMSPricingSettings
        return SMSPricingSettings.calculate_sms_parts(self.message)


class SMSRecipient(models.Model):
    STATUS = [('pending', 'Pending'), ('sent', 'Sent'), ('failed', 'Failed'), ('delivered', 'Delivered')]

    campaign = models.ForeignKey(SMSCampaign, on_delete=models.CASCADE, related_name='recipients')
    phone = models.CharField(max_length=20)
    name = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    message_id = models.CharField(max_length=100, blank=True)
    error_message = models.CharField(max_length=255, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.phone} - {self.status}'


class SMSLog(models.Model):
    """Log for individual API SMS sends (not campaigns)"""
    STATUS = [('sent', 'Sent'), ('failed', 'Failed'), ('delivered', 'Delivered')]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='sms_logs')
    app = models.ForeignKey('accounts.ProductApp', null=True, blank=True, on_delete=models.SET_NULL, related_name='sms_logs')
    phone = models.CharField(max_length=20)
    message = models.TextField()
    sender_id = models.CharField(max_length=11, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='sent')
    message_id = models.CharField(max_length=100, blank=True)
    credits_used = models.PositiveIntegerField(default=1)
    source = models.CharField(max_length=20, default='web', choices=[('web', 'Web'), ('api', 'API')])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
