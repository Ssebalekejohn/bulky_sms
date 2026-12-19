from django.db import models
from django.conf import settings


class EmailCampaign(models.Model):
    STATUS = [
        ('draft', 'Draft'),
        ('scheduled', 'Scheduled'),
        ('sending', 'Sending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='email_campaigns')
    app = models.ForeignKey('accounts.ProductApp', null=True, blank=True, on_delete=models.SET_NULL, related_name='email_campaigns')
    name = models.CharField(max_length=100)
    subject = models.CharField(max_length=255)
    body_text = models.TextField(help_text='Plain text version')
    body_html = models.TextField(blank=True, help_text='HTML version (optional)')
    from_name = models.CharField(max_length=100, blank=True)
    from_email = models.EmailField(blank=True)
    reply_to = models.EmailField(blank=True)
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


class EmailRecipient(models.Model):
    STATUS = [('pending', 'Pending'), ('sent', 'Sent'), ('failed', 'Failed')]

    campaign = models.ForeignKey(EmailCampaign, on_delete=models.CASCADE, related_name='recipients')
    email = models.EmailField()
    name = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    error_message = models.CharField(max_length=255, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.email} - {self.status}'


class EmailLog(models.Model):
    STATUS = [('sent', 'Sent'), ('failed', 'Failed')]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='email_logs')
    app = models.ForeignKey('accounts.ProductApp', null=True, blank=True, on_delete=models.SET_NULL, related_name='email_logs')
    to_email = models.EmailField()
    subject = models.CharField(max_length=255)
    body_text = models.TextField()
    from_email = models.EmailField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default='sent')
    error_message = models.CharField(max_length=255, blank=True)
    credits_used = models.PositiveIntegerField(default=1)
    source = models.CharField(max_length=20, default='web', choices=[('web', 'Web'), ('api', 'API')])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class EmailContact(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='email_contacts')
    name = models.CharField(max_length=100, blank=True)
    email = models.EmailField()
    group = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'email')
        ordering = ['name']

    def __str__(self):
        return f'{self.name} <{self.email}>'


class SenderDomain(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='sender_domains')
    domain = models.CharField(max_length=253)
    dkim_selector = models.CharField(max_length=63, default='wamz')
    dkim_private_key = models.TextField()
    dkim_public_key_txt = models.TextField()
    spf_verified = models.BooleanField(default=False)
    dkim_verified = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'domain')
        ordering = ['-created_at']

    def __str__(self):
        status = 'verified' if self.is_verified else 'pending'
        return f'{self.domain} ({status})'

    @property
    def dkim_host(self):
        return f'{self.dkim_selector}._domainkey'

    @property
    def dkim_fqdn(self):
        return f'{self.dkim_selector}._domainkey.{self.domain}'

    @property
    def expected_spf(self):
        from .domains import spf_record_value
        return spf_record_value()
